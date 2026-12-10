"""Workspace membership through real HTTP routes, including the founder's default workspace after handoff."""

import asyncio

import pytest

from personascore.general.backend.api.client_testing import OTHER_USER, TEST_USER, api_client
from personascore.general.backend.store import Store

pytestmark = [pytest.mark.record_store, pytest.mark.component]


async def test_founder_can_hand_off_the_same_workspace_without_regaining_access(
    store: Store, monkeypatch: pytest.MonkeyPatch
):
    """Accepting, promoting and leaving preserve the project and make the second owner independent."""
    await store.ensure_indexes()
    async with api_client(store, monkeypatch) as founder, api_client(store, monkeypatch, user=OTHER_USER) as teammate:
        workspace = (await founder.get("/api/me")).json()["workspaces"][0]["id"]
        team = f"/api/workspaces/{workspace}/team"
        project = (await founder.post(f"/api/workspaces/{workspace}/projects", json={"name": "Shared product"})).json()["id"]
        assert (await teammate.get(team)).status_code == 404
        invitation = await founder.post(f"{team}/invitations", json={"email": OTHER_USER.email})
        assert invitation.status_code == 201, invitation.text
        token = invitation.json()["token"]
        join = f"/api/invitations/{token}"
        assert (await founder.post(join)).status_code == 403
        assert (await teammate.get(join)).status_code == 200
        assert (await teammate.get(team)).status_code == 404
        for response in await asyncio.gather(teammate.post(join), teammate.post(join)):
            assert response.status_code == 200, response.text
        assert (await teammate.get(f"/api/projects/{project}")).status_code == 200
        assert (await teammate.post(f"{team}/invitations", json={"email": "another@example.com"})).status_code == 403
        assert (await founder.patch(f"{team}/members/{OTHER_USER.user_id}", json={"role": "owner"})).status_code == 204
        assert (await founder.delete(f"{team}/members/{TEST_USER.user_id}")).status_code == 204
        assert (await founder.get("/api/me")).json()["workspaces"][0]["id"] != workspace
        assert (await founder.get(f"/api/projects/{project}")).status_code == 404
        assert (await teammate.delete(f"{team}/members/{OTHER_USER.user_id}")).status_code == 409
        assert (await teammate.get(f"/api/projects/{project}")).status_code == 200


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "", ""),
        ("PATCH", "", {"name": "changed"}),
        ("POST", "/invitations", {"email": "x@example.com"}),
        ("DELETE", "/invitations/unknown", None),
        ("PATCH", "/members/someone", {"role": "owner"}),
        ("DELETE", "/members/someone", None),
    ],
)
async def test_every_management_route_conceals_other_workspaces(store: Store, workspace, monkeypatch, method, path, body):
    """A guessed workspace id is indistinguishable from a missing workspace on each management surface."""
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        response = await client.request(method, f"/api/workspaces/{workspace.id}/team" + path, json=body)
        assert response.status_code == 404, response.text


async def test_revocation_expiry_and_removal_invalidate_old_links(store: Store, workspace, monkeypatch):
    """A new invitation after revocation, expiry or removal must grant fresh consent."""
    from datetime import timedelta

    from personascore.ontology.backend.stored import now

    endpoint = f"/api/workspaces/{workspace.id}/team/invitations"
    async with api_client(store, monkeypatch) as owner, api_client(store, monkeypatch, user=OTHER_USER) as member:

        async def issue():
            result = await owner.post(endpoint, json={"email": " O@EXAMPLE.COM "})
            assert result.status_code == 201, result.text
            return result.json()["token"]

        original = await issue()
        assert (await owner.post(endpoint, json={"email": OTHER_USER.email})).status_code == 429
        assert (await owner.delete(endpoint + "/" + original)).status_code == 204
        assert (await member.post("/api/invitations/" + original)).status_code == 404
        expired = await issue()
        await store.db["workspace_invitations"].update_one(
            {"token": expired}, {"$set": {"expires": now() - timedelta(seconds=1)}}
        )
        assert (await member.get("/api/invitations/" + expired)).status_code == 404
        active = await issue()
        assert len({original, expired, active}) == 3
        assert (await member.post("/api/invitations/" + active)).status_code == 200
        assert (await owner.delete(f"/api/workspaces/{workspace.id}/team/members/{OTHER_USER.user_id}")).status_code == 204
        assert (await member.post("/api/invitations/" + active)).status_code == 404


@pytest.mark.parametrize("email", [None, "o@example.com"])
async def test_invitation_requires_a_verified_mailbox_before_lookup(store: Store, monkeypatch, email):
    """Missing and unverified addresses both receive verification instructions even for an unknown token."""
    from personascore.general.backend.tenancy.auth import User

    async with api_client(store, monkeypatch, user=User(user_id=OTHER_USER.user_id, email=email)) as client:
        for method in ("GET", "POST"):
            assert (await client.request(method, "/api/invitations/unknown")).status_code == 403


async def test_two_owners_leaving_concurrently_always_leave_one_owner(store: Store, workspace, monkeypatch):
    """An owner count in two independent snapshots cannot authorize two final departures."""
    from personascore.ontology.backend.enums import MemberRole
    from personascore.ontology.backend.scope import WorkspaceScope

    await store.memberships.add(workspace.id, OTHER_USER.user_id, MemberRole.owner)
    async with api_client(store, monkeypatch) as first, api_client(store, monkeypatch, user=OTHER_USER) as second:
        path = f"/api/workspaces/{workspace.id}/team/members/"
        responses = await asyncio.gather(first.delete(path + TEST_USER.user_id), second.delete(path + OTHER_USER.user_id))
        assert sorted(r.status_code for r in responses) == [204, 409]
        remaining = await store.teams.roster(WorkspaceScope(workspace.id))
        assert len(remaining) == 1 and remaining[0].role == MemberRole.owner


async def test_accept_and_revoke_racing_have_one_winner(store: Store, workspace, monkeypatch):
    """A successful revoke never leaves a membership behind."""
    path = f"/api/workspaces/{workspace.id}/team/invitations"
    async with api_client(store, monkeypatch) as owner, api_client(store, monkeypatch, user=OTHER_USER) as member:
        token = (await owner.post(path, json={"email": OTHER_USER.email})).json()["token"]
        joined, revoked = await asyncio.gather(member.post("/api/invitations/" + token), owner.delete(path + "/" + token))
        assert (joined.status_code, revoked.status_code) in {(200, 404), (404, 204)}
        assert bool(await store.memberships.get(workspace.id, OTHER_USER.user_id)) == (joined.status_code == 200)


async def test_resend_keeps_copy_link_after_failed_delivery(store: Store, workspace, monkeypatch):
    """An explicit resend changes email status while keeping the owner's copied link usable."""
    from datetime import timedelta

    from personascore.ontology.backend.stored import now
    from personascore.workspace.backend import team

    attempts = []

    async def send(_settings, invite, _name):
        attempts.append(invite.attempt)
        return len(attempts) > 1

    monkeypatch.setattr(team, "send_invitation", send)
    path = f"/api/workspaces/{workspace.id}/team"
    async with api_client(store, monkeypatch) as owner:
        first = (await owner.post(path + "/invitations", json={"email": OTHER_USER.email})).json()
        assert first["delivery"] == "failed"
        await store.db["workspace_invitations"].update_one(
            {"token": first["token"]}, {"$set": {"attempted_at": now() - timedelta(minutes=2)}}
        )
        second = (await owner.post(path + "/invitations", json={"email": OTHER_USER.email})).json()
        assert second == {**first, "delivery": "sent"}
        assert (await owner.get(path)).json()["invitations"] == [second]
        assert len(set(attempts)) == 2


async def test_member_works_in_future_projects_but_cannot_administer_other_workspaces(store: Store, workspace, monkeypatch):
    """Renaming and adding projects don't change who holds access, and newcomer roles remain ordinary members."""
    from personascore.general.backend.store.users import UserRecord
    from personascore.ontology.backend.enums import MemberRole

    await store.memberships.add(workspace.id, OTHER_USER.user_id, MemberRole.member)
    await store.users.record_seen(UserRecord(id=OTHER_USER.user_id, name=OTHER_USER.name, email=OTHER_USER.email))
    path = f"/api/workspaces/{workspace.id}/team"
    async with api_client(store, monkeypatch) as owner, api_client(store, monkeypatch, user=OTHER_USER) as member:
        assert (await owner.patch(path, json={"name": "  Product  "})).status_code == 204
        info = (await member.get(path)).json()
        assert info["name"] == "Product" and not info["owner"] and info["invitations"] == []
        assert any(person["label"] == OTHER_USER.name for person in info["members"])
        assert (await member.patch(path, json={"name": "changed"})).status_code == 403
        assert (await owner.post(path + "/invitations", json={"email": OTHER_USER.email})).status_code == 409
        project = (await owner.post(f"/api/workspaces/{workspace.id}/projects", json={"name": "Next product"})).json()["id"]
        assert (
            await member.put(f"/api/projects/{project}/product", json={"product": {"description": "Updated by a teammate"}})
        ).status_code == 200
        personal = (await owner.get("/api/me")).json()["workspaces"][0]["id"]
        assert (await member.get(f"/api/workspaces/{personal}/projects")).status_code == 404
