# pyright: strict
"""Atomic workspace membership changes and email-bound invitations on the existing membership collection."""

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from secrets import token_urlsafe
from string import ascii_lowercase, ascii_uppercase
from typing import Literal
from uuid import uuid4

from pydantic import Field
from pymongo.asynchronous.client_session import AsyncClientSession

from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.document_database import DocumentDatabase
from personascore.general.backend.store.memberships import Membership, membership_id
from personascore.ontology.backend.enums import MemberRole
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.ontology.backend.stored import StoredModel, now


def mailbox(address: str) -> str:
    """Fold ASCII casing only. Unicode case folding could grant access to a distinct mailbox."""
    return address.translate(str.maketrans(ascii_uppercase, ascii_lowercase))


class TeamError(Exception):
    """An expected refusal safe to show to a workspace user."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class Invitation(StoredModel):
    """One current invitation per workspace and normalized address."""

    workspace_id: str = Field(description="Workspace granting access.")
    email: str = Field(description="Verified mailbox required to redeem.")
    token: str = Field(description="Opaque secret used in the invitation URL.")
    expires: datetime = Field(description="End of the seven-day acceptance window.")
    accepted: str | None = Field(default=None, description="UID that redeemed the invitation.")
    delivery: Literal["pending", "sent", "failed"] = Field(default="pending", description="Email submission state.")
    attempt: str = Field(description="Idempotency key for this delivery.")
    attempted_at: datetime = Field(description="Most recent send request.")


class Teams:
    """Serialize team changes on the workspace document to prevent concurrent last-owner removals."""

    def __init__(self, db: Db) -> None:
        self.db = db
        self.workspaces = db["workspaces"]
        self.members = db["memberships"]
        self.invites = db["workspace_invitations"]

    async def ensure_indexes(self) -> None:
        """Tokens are unique, and each workspace can invite an address once."""
        await self.invites.create_index("token", unique=True)
        await self.invites.create_index([("workspace_id", 1), ("email", 1)], unique=True)
        await self.invites.create_index("expires", expireAfterSeconds=0)
        await self.members.create_index("workspace_id")

    async def _change[T](self, scope: WorkspaceScope, action: Callable[[AsyncClientSession | None], Awaitable[T]]) -> T:
        async def locked(session: AsyncClientSession | None) -> T:
            # Taking the same write lock before reading roles rules out snapshot-isolation write skew.
            result = await self.workspaces.update_one(
                {"_id": scope.workspace_id}, {"$inc": {"team_revision": 1}}, session=session
            )
            if not result.matched_count:
                raise TeamError(404, "That workspace was not found.")
            return await action(session)

        if isinstance(self.db, DocumentDatabase):
            return await self.db.transaction(lambda: locked(None))
        async with self.db.client.start_session() as session:
            return await session.with_transaction(locked)

    async def bootstrap(self, scope: WorkspaceScope, user_id: str) -> bool:
        """Repair first-sign-in provisioning only while this is still the user's personal workspace."""

        async def create(session: AsyncClientSession | None) -> bool:
            if not await self.workspaces.find_one({"_id": scope.workspace_id, "personal_for": user_id}, session=session):
                return False
            await self._add(scope, user_id, MemberRole.owner, session)
            return True

        return await self._change(scope, create)

    async def _add(self, scope: WorkspaceScope, user_id: str, role: MemberRole, session: AsyncClientSession | None) -> None:
        member = Membership(
            id=membership_id(scope.workspace_id, user_id), workspace_id=scope.workspace_id, user_id=user_id, role=role
        )
        await self.members.update_one({"_id": member.id}, {"$setOnInsert": member.to_record()}, upsert=True, session=session)

    async def _owner(self, scope: WorkspaceScope, user_id: str, session: AsyncClientSession | None) -> None:
        member = await self.members.find_one({**scope.filter(), "user_id": user_id}, session=session)
        if not member:
            raise TeamError(404, "That workspace was not found.")
        if member["role"] != MemberRole.owner:
            raise TeamError(403, "Only workspace owners can manage the team.")

    async def rename(self, scope: WorkspaceScope, actor: str, name: str) -> None:
        """Rename without moving any workspace resources."""

        async def change(session: AsyncClientSession | None) -> None:
            await self._owner(scope, actor, session)
            await self.workspaces.update_one({"_id": scope.workspace_id}, {"$set": {"name": name}}, session=session)

        await self._change(scope, change)

    async def membership(self, scope: WorkspaceScope, actor: str, user_id: str, role: MemberRole | None) -> None:
        """Change a role or remove a member, detaching the founder's default on handoff."""

        async def change(session: AsyncClientSession | None) -> None:
            if actor != user_id or role is not None:
                await self._owner(scope, actor, session)
            target = {**scope.filter(), "user_id": user_id}
            member = await self.members.find_one(target, session=session)
            if not member:
                raise TeamError(404, "That member was not found.")
            # Detachment and the role change commit together, including when the founder is removed by a co-owner.
            if member["role"] == MemberRole.owner and role != MemberRole.owner:
                if await self.members.count_documents({**scope.filter(), "role": "owner"}, session=session) <= 1:
                    raise TeamError(409, "Promote another member to owner first.")
                await self.workspaces.update_one(
                    {"_id": scope.workspace_id, "personal_for": user_id}, {"$unset": {"personal_for": ""}}, session=session
                )
            if role is None:
                await self.members.delete_one(target, session=session)
                await self.invites.delete_many({**scope.filter(), "accepted": user_id}, session=session)
            else:
                await self.members.update_one(target, {"$set": {"role": role}}, session=session)

        await self._change(scope, change)

    async def roster(self, scope: WorkspaceScope) -> list[Membership]:
        """Current members, in join order."""
        return [Membership.model_validate(row) async for row in self.members.find(scope.filter()).sort("created_at", 1)]

    async def pending(self, scope: WorkspaceScope) -> list[Invitation]:
        """Only live invitations belong on the owner's screen."""
        return [
            Invitation.model_validate(row)
            async for row in self.invites.find({**scope.filter(), "accepted": None, "expires": {"$gt": now()}})
        ]

    async def issue(self, scope: WorkspaceScope, actor: str, email: str) -> Invitation:
        """Create or resend. Serialize duplicate requests and limit sends across the workspace."""

        async def create(session: AsyncClientSession | None) -> Invitation:
            await self._owner(scope, actor, session)
            # User profiles reflect Firebase's most recent sighting. Acceptance always checks the live verified token.
            ids = await self.members.distinct("user_id", scope.filter(), session=session)
            profiles = self.db["users"].find({"_id": {"$in": ids}}, {"email": 1}, session=session)
            if any(mailbox(row.get("email") or "") == email for row in await profiles.to_list()):
                raise TeamError(409, "This person is already on the team.")
            instant = now()
            key = {**scope.filter(), "email": email}
            previous = await self.invites.find_one(key, session=session)
            live = previous and previous["expires"] > instant and not previous.get("accepted")
            if live and previous and previous["attempted_at"] > instant - timedelta(minutes=1):
                raise TeamError(429, "Wait one minute before resending this invitation.")
            # Record attempts independently of revocation, so cancelling an invitation cannot reset the limit.
            workspace = await self.workspaces.find_one({"_id": scope.workspace_id}, session=session)
            recent = [stamp for stamp in (workspace or {}).get("team_sends", []) if stamp > instant - timedelta(hours=1)]
            if len(recent) >= 30:
                raise TeamError(429, "This workspace has reached its hourly email limit. Try again later.")
            await self.workspaces.update_one(
                {"_id": scope.workspace_id}, {"$set": {"team_sends": [*recent, instant]}}, session=session
            )
            invite = Invitation(
                id=previous["_id"] if previous else uuid4().hex,
                workspace_id=scope.workspace_id,
                email=email,
                token=previous["token"] if live and previous else token_urlsafe(32),
                expires=instant + timedelta(days=7),
                attempt=uuid4().hex,
                attempted_at=instant,
            )
            await self.invites.replace_one(key, invite.to_record(), upsert=True, session=session)
            return invite

        return await self._change(scope, create)

    async def delivered(self, scope: WorkspaceScope, invite: Invitation, *, sent: bool) -> None:
        """A delayed response cannot overwrite the state of a later send."""
        await self.invites.update_one(
            {**scope.filter(), "attempt": invite.attempt}, {"$set": {"delivery": "sent" if sent else "failed"}}
        )

    async def revoke(self, scope: WorkspaceScope, actor: str, token: str) -> None:
        """A revoke racing acceptance either cancels a live invitation or reports it is gone."""

        async def delete(session: AsyncClientSession | None) -> None:
            await self._owner(scope, actor, session)
            if not (
                await self.invites.delete_one({**scope.filter(), "token": token, "accepted": None}, session=session)
            ).deleted_count:
                raise TeamError(404, "That pending invitation was not found.")

        await self._change(scope, delete)

    async def resolve(self, token: str, email: str, user_id: str, *, accept: bool) -> str:
        """Locate the invitation by its secret, then bind any grant to the verified mailbox and workspace."""
        row = await self.invites.find_one({"token": token})
        if not row:
            raise TeamError(404, "This invitation is no longer available.")
        scope = WorkspaceScope(row["workspace_id"])

        # A preview never grants access. Acceptance rereads under the same lock used by revocation.
        async def check(session: AsyncClientSession | None) -> str:
            current = await self.invites.find_one(
                {**scope.filter(), "token": token, "expires": {"$gt": now()}}, session=session
            )
            if not current:
                raise TeamError(404, "This invitation is no longer available.")
            if current["email"] != email or current.get("accepted") not in (None, user_id):
                raise TeamError(403, "Sign in with the verified email address that received this invitation.")
            # Consuming the token and inserting the membership share a commit, so retries cannot resurrect a grant.
            if accept and current.get("accepted") is None:
                await self._add(scope, user_id, MemberRole.member, session)
                await self.invites.update_one({"_id": current["_id"]}, {"$set": {"accepted": user_id}}, session=session)
            return scope.workspace_id

        return await self._change(scope, check) if accept else await check(None)
