"""Price and fund work in tests, now that billing always runs.

Every research and scoring run reserves its price from the workspace's wallet (billing/usage.py). A new wallet
holds the starter grant and one free research run, so a test that starts more work than that funds the wallet
first with `fund`, and a route test that must approve a price asks the quote route with `research_quote_id`, as the web app
and the public API do.
"""

from __future__ import annotations

import httpx

from personascore.general.backend.store import Store
from personascore.ontology.backend.scope import WorkspaceScope


async def fund(store: Store, workspace: WorkspaceScope, scores: int, purchase_id: str = "purchase-test") -> None:
    """Add `scores` to the workspace's balance as a completed purchase would, opening the wallet first."""
    await store.wallet.open(workspace)
    await store.wallet.post(workspace, purchase_id, "purchase", scores)


async def research_quote_id(
    client: httpx.AsyncClient, project_id: str, *, persona_id: str | None = None, authoring_request_id: str | None = None
) -> str:
    """Price a saved or proposed persona's research using the application contract."""
    target = {"kind": "persona_research"}
    if persona_id is not None:
        target["persona_id"] = persona_id
    if authoring_request_id is not None:
        target["authoring_request_id"] = authoring_request_id
    response = await client.post(f"/api/projects/{project_id}/billing/quote", json={"pricing_target": target})
    assert response.status_code == 200, response.text
    return response.json()["id"]
