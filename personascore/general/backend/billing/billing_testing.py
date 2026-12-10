"""Price and fund work in tests, now that billing always runs.

Every research and scoring run reserves its price from the workspace's wallet (billing/usage.py). A new wallet
holds the starter grant and one free research run, so a test that starts more work than that funds the wallet
first with `fund`, and a route test that must approve a price asks the quote route with `quote_id`, as the web app
and the public API do.
"""

from __future__ import annotations

import httpx

from personascore.general.backend.store import Store
from personascore.ontology.backend.scope import OrgScope


async def fund(store: Store, org: OrgScope, scores: int, purchase_id: str = "purchase-test") -> None:
    """Add `scores` to the workspace's balance as a completed purchase would, opening the wallet first."""
    await store.wallet.open(org)
    await store.wallet.post(org, purchase_id, "purchase", scores)


async def quote_id(client: httpx.AsyncClient, project_id: str, **body: object) -> str:
    """Ask the app's quote route to price the work in `body` and return the quote's id, failing if it refuses."""
    response = await client.post(f"/api/projects/{project_id}/billing/quote", json=body)
    assert response.status_code == 200, response.text
    return response.json()["id"]
