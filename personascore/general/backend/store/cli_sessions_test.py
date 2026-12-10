"""A terminal redeems its own approval once and loses access when the owner disconnects it."""

import base64
import hashlib

import pytest

from personascore.general.backend.store import Store

pytestmark = [pytest.mark.component, pytest.mark.record_store]


async def test_approved_terminal_can_exchange_refresh_and_disconnect(store: Store):
    verifier = "a" * 43
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    sessions = store.cli_sessions
    code = await sessions.approve(user_id="member", challenge=challenge, origin="https://example.test", auth_time=100)
    assert await sessions.exchange(code, "b" * 43, "https://example.test") is None
    assert await sessions.exchange(code, verifier, "https://other.test") is None
    pair = await sessions.exchange(code, verifier, "https://example.test")
    assert pair is not None
    assert await sessions.exchange(code, verifier, "https://example.test") is None
    identity = await sessions.identity(pair.access_token, "https://example.test")
    assert identity is not None and identity.user_id == "member"
    renewed = await sessions.refresh(pair.refresh_token, "https://example.test")
    assert renewed is not None
    assert await sessions.refresh(pair.refresh_token, "https://example.test") is None
    assert await sessions.revoke("someone-else", identity.id) is False
    assert await sessions.revoke("member", identity.id)
    assert await sessions.identity(renewed.access_token, "https://example.test") is None
    assert await sessions.refresh(renewed.refresh_token, "https://example.test") is None
