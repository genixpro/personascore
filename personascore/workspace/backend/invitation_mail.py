# pyright: strict
"""Transactional email delivery for workspace invitations through the configured AgentMail inbox."""

from urllib.parse import quote

import httpx

from personascore.general.backend.config import Settings
from personascore.general.backend.store.teams import Invitation


async def send_invitation(settings: Settings, invite: Invitation, name: str) -> bool:
    """Submit once per delivery attempt; the link also works when the provider is unavailable."""
    if not settings.agentmail_api_key or not settings.agentmail_inbox_id:
        return False
    url = f"{settings.resolved_public_origin}/invite/{invite.token}"
    inbox = quote(settings.agentmail_inbox_id, safe="")
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            result = await client.post(
                f"https://api.agentmail.to/v0/inboxes/{inbox}/messages/send",
                headers={"Authorization": f"Bearer {settings.agentmail_api_key}", "Idempotency-Key": invite.attempt},
                json={
                    "to": [invite.email],
                    "subject": "Invitation to a Persona Score workspace",
                    "text": (
                        f"You have been invited to join {name} on Persona Score. "
                        "Members can work in every project and use workspace credits.\n\n"
                        f"Review your invitation: {url}\n\n"
                        f"Sign in with {invite.email} within seven days to join."
                    ),
                },
            )
            return result.is_success
    except httpx.RequestError:
        return False
