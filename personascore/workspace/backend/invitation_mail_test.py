"""The AgentMail wire adapter tested locally with a fake HTTP transport."""

import pytest

pytestmark = pytest.mark.unit


async def test_agentmail_uses_the_workspace_sender_and_delivery_attempt_key(monkeypatch):
    """Exercise the real wire adapter locally, including a rejected send and a connection failure."""
    import httpx

    from personascore.general.backend.config import Settings
    from personascore.general.backend.store.teams import Invitation
    from personascore.ontology.backend.stored import now
    from personascore.workspace.backend.invitation_mail import send_invitation

    settings = Settings(
        agentmail_api_key="test-credential", agentmail_inbox_id="team@example.org", public_origin="https://test.invalid"
    )
    invitation = Invitation(
        id="one",
        workspace_id="workspace_a",
        email="recipient@example.org",
        token="opaque",
        expires=now(),
        attempt="attempt-id",
        attempted_at=now(),
    )
    requests = []

    async def post(_client, url, *, headers, json):
        requests.append((url, headers, json))
        if len(requests) == 3:
            raise httpx.ConnectError("unreachable")
        return httpx.Response(200 if len(requests) == 1 else 429)

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    assert await send_invitation(settings, invitation, "Demo")
    assert not await send_invitation(settings, invitation, "Demo")
    assert not await send_invitation(settings, invitation, "Demo")
    url, headers, body = requests[0]
    assert url.endswith("/team%40example.org/messages/send")
    assert headers["Idempotency-Key"] == invitation.attempt
    assert body["to"] == [invitation.email] and "https://test.invalid/invite/opaque" in body["text"]
