"""An agent connection's refresh tokens rotate, and survive a client that never received the rotated pair."""

from datetime import timedelta

import pytest
from mcp.server.auth.provider import AuthorizationParams

from personascore.general.backend.store import Store, agent_connections
from personascore.general.backend.store.agent_connections import PendingConsent
from personascore.general.backend.store.api_keys import KeyInfo
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.ontology.backend.stored import now

pytestmark = [pytest.mark.component, pytest.mark.record_store]

SCOPE = WorkspaceScope("workspace_1")


async def _connected(store: Store) -> tuple[str, str]:
    """A connection approved for "agent", and the refresh token of its first pair."""
    key = KeyInfo(
        id="conn_1",
        workspace_id=SCOPE.workspace_id,
        project_id=None,
        name="Test agent",
        grants=["read"],
        created_by="member",
        expires_at=now() + timedelta(days=90),
    )
    params = AuthorizationParams(
        state="s",
        scopes=["connect"],
        code_challenge="c" * 43,
        redirect_uri="https://example.test/callback",  # pyright: ignore[reportArgumentType]
        redirect_uri_provided_explicitly=True,
    )
    code = await store.agent_connections.approve(
        SCOPE, key, PendingConsent(client_id="agent", name="Test agent", params=params)
    )
    first = await store.agent_connections.exchange("code", code, "agent")
    assert first is not None and first.refresh_token is not None
    return code, first.refresh_token


async def test_a_refresh_whose_answer_was_lost_can_be_retried_with_the_replaced_token(store: Store):
    """A cold start answered one refresh after the client had given up; its retry must not end the connection."""
    _, refresh = await _connected(store)
    lost = await store.agent_connections.exchange("refresh", refresh, "agent")
    assert lost is not None
    assert await store.agent_connections.credential("refresh", refresh) is not None
    retried = await store.agent_connections.exchange("refresh", refresh, "agent")
    assert retried is not None and retried.access_token != lost.access_token
    assert await store.agent_connections.credential("access", retried.access_token) is not None
    # Only the newest pair works: the pair the client never saw is replaced.
    assert await store.agent_connections.credential("access", lost.access_token) is None
    assert retried.refresh_token is not None
    assert await store.agent_connections.exchange("refresh", retried.refresh_token, "agent") is not None


async def test_a_replaced_refresh_token_stops_working_once_its_grace_ends(store: Store, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(agent_connections, "REFRESH_GRACE", timedelta(0))
    _, refresh = await _connected(store)
    assert await store.agent_connections.exchange("refresh", refresh, "agent") is not None
    assert await store.agent_connections.exchange("refresh", refresh, "agent") is None
    assert await store.agent_connections.credential("refresh", refresh) is None


async def test_retrying_a_replaced_token_never_extends_its_grace(store: Store):
    """Each retry issues a new pair but keeps the first replacement's deadline, so a stolen token cannot live on."""
    _, refresh = await _connected(store)
    assert await store.agent_connections.exchange("refresh", refresh, "agent") is not None
    first = await store.agent_connections.credential("refresh", refresh)
    assert await store.agent_connections.exchange("refresh", refresh, "agent") is not None
    again = await store.agent_connections.credential("refresh", refresh)
    assert first is not None and again is not None and again.until == first.until


async def test_a_revoked_connection_refuses_the_replaced_token_too(store: Store):
    _, refresh = await _connected(store)
    assert await store.agent_connections.exchange("refresh", refresh, "agent") is not None
    assert await store.agent_connections.revoke(SCOPE, "conn_1", "member")
    assert await store.agent_connections.exchange("refresh", refresh, "agent") is None


async def test_another_client_cannot_redeem_the_replaced_token(store: Store):
    _, refresh = await _connected(store)
    assert await store.agent_connections.exchange("refresh", refresh, "agent") is not None
    assert await store.agent_connections.exchange("refresh", refresh, "someone-else") is None
