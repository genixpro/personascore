# pyright: strict
"""Workspace team administration. The existing tenant dependency still protects every project."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, StringConstraints

from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.teams import Invitation, TeamError, mailbox
from personascore.general.backend.tenancy.auth import User, current_user, get_store, require_verified_email
from personascore.general.backend.tenancy.scope import WorkspaceAccess, load_workspace
from personascore.ontology.backend.enums import MemberRole
from personascore.workspace.backend.invitation_mail import send_invitation

router = APIRouter(prefix="/api", tags=["workspace"])
TEAM = "/workspaces/{workspace_id}/team"


class InviteAddress(BaseModel):
    """The mailbox to which the invitation is bound."""

    email: Annotated[
        str,
        StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+$"),
    ] = Field(description="Recipient email address.")


class WorkspaceName(BaseModel):
    """The workspace display name shown to members and invitees."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] = Field(
        description="Workspace display name."
    )


class RoleChange(BaseModel):
    """Role to assign to a current member."""

    role: MemberRole = Field(description="New workspace role.")


class RosterEntry(RoleChange):
    """Identity displayed on the team roster."""

    user_id: str = Field(description="Member's user ID.")
    label: str = Field(description="Display name, email, or user ID.")
    email: str | None = Field(description="Last known account email.")


class TeamInvitation(BaseModel):
    """Invitation details reserved for owners."""

    email: str = Field(description="Invited mailbox.")
    token: str = Field(description="Secret used by the copy invitation link action.")
    delivery: Literal["pending", "sent", "failed"] = Field(description="AgentMail submission status.")

    @classmethod
    def from_record(cls, record: Invitation) -> TeamInvitation:
        """Exclude backend delivery identifiers from the wire shape."""
        return cls(email=record.email, token=record.token, delivery=record.delivery)


class TeamView(WorkspaceName):
    """Roster and viewer permissions, with invitation details only for owners."""

    user_id: str = Field(description="Current user's UID.")
    owner: bool = Field(description="Whether this viewer can manage the team.")
    members: list[RosterEntry] = Field(description="Workspace members.")
    invitations: list[TeamInvitation] = Field(description="Pending invitations visible to this viewer.")


class JoinWorkspace(WorkspaceName):
    """Workspace named on the review screen and destination after joining."""

    workspace_id: str = Field(description="Workspace ID.")


@router.get(TEAM)
async def team(access: WorkspaceAccess = Depends(load_workspace), store: Store = Depends(get_store)) -> TeamView:
    """Show members their teammates and owners their invitations."""
    members: list[RosterEntry] = []
    roster = await store.teams.roster(access.scope)
    profiles = await store.users.get_many([member.user_id for member in roster])
    for member in roster:
        profile = profiles.get(member.user_id)
        email = profile.email if profile else None
        label = (profile.name if profile else None) or email or member.user_id
        members.append(RosterEntry(user_id=member.user_id, label=label, email=email, role=member.role))
    # A roster member never receives the pending addresses or their invitation tokens.
    owner = access.membership.role == MemberRole.owner
    pending = await store.teams.pending(access.scope) if owner else []
    return TeamView(
        name=access.workspace.name,
        user_id=access.membership.user_id,
        owner=owner,
        members=members,
        invitations=[TeamInvitation.from_record(i) for i in pending],
    )


@router.patch(TEAM, status_code=204)
async def rename(
    body: WorkspaceName, access: WorkspaceAccess = Depends(load_workspace), store: Store = Depends(get_store)
) -> Response:
    """Rename the workspace."""
    await store.teams.rename(access.scope, access.membership.user_id, body.name)
    return Response(status_code=204)


@router.patch(TEAM + "/members/{user_id}", status_code=204)
async def set_role(
    user_id: str, body: RoleChange, access: WorkspaceAccess = Depends(load_workspace), store: Store = Depends(get_store)
) -> Response:
    """Promote or demote a member."""
    await store.teams.membership(access.scope, access.membership.user_id, user_id, body.role)
    return Response(status_code=204)


@router.delete(TEAM + "/members/{user_id}", status_code=204)
async def remove(
    user_id: str, access: WorkspaceAccess = Depends(load_workspace), store: Store = Depends(get_store)
) -> Response:
    """Leave the workspace or remove a teammate."""
    await store.teams.membership(access.scope, access.membership.user_id, user_id, None)
    return Response(status_code=204)


@router.post(TEAM + "/invitations", status_code=201)
async def invite(
    body: InviteAddress,
    access: WorkspaceAccess = Depends(load_workspace),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> TeamInvitation:
    """Create an invitation before attempting delivery so a failed email can still be shared."""
    record = await store.teams.issue(access.scope, access.membership.user_id, mailbox(body.email))
    sent = await send_invitation(settings, record, access.workspace.name)
    await store.teams.delivered(access.scope, record, sent=sent)
    record.delivery = "sent" if sent else "failed"
    return TeamInvitation.from_record(record)


@router.delete(TEAM + "/invitations/{token}", status_code=204)
async def revoke(
    token: str, access: WorkspaceAccess = Depends(load_workspace), store: Store = Depends(get_store)
) -> Response:
    """Cancel an invitation before acceptance."""
    await store.teams.revoke(access.scope, access.membership.user_id, token)
    return Response(status_code=204)


async def _invitation(token: str, user: User, store: Store, *, accept: bool) -> JoinWorkspace:
    email = require_verified_email(user)
    workspace_id = await store.teams.resolve(token, mailbox(email), user.user_id, accept=accept)
    workspace = await store.workspaces.get(workspace_id)
    if not workspace:
        raise TeamError(404, "This invitation is no longer available.")
    return JoinWorkspace(workspace_id=workspace.id, name=workspace.name)


@router.get("/invitations/{token}")
async def preview_invitation(
    token: str, user: User = Depends(current_user), store: Store = Depends(get_store)
) -> JoinWorkspace:
    """Opening the link only previews the workspace."""
    return await _invitation(token, user, store, accept=False)


@router.post("/invitations/{token}")
async def accept_invitation(
    token: str, user: User = Depends(current_user), store: Store = Depends(get_store)
) -> JoinWorkspace:
    """Explicitly join with the matching verified account."""
    return await _invitation(token, user, store, accept=True)
