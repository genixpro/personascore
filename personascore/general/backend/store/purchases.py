"""Workspace-scoped purchase intents pin the terms before session creation at Stripe."""

from pydantic import Field
from pymongo.errors import DuplicateKeyError

from personascore.general.backend.store.database_types import Db
from personascore.ontology.backend.ids import WorkspaceId
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.ontology.backend.stored import StoredModel


class Purchase(StoredModel):
    """Terms of a pack purchase, independent of future catalog edits."""

    workspace_id: WorkspaceId = Field(description="Workspace buying this pack.")
    credits: int = Field(gt=0, description="Credits purchased.")
    cents: int = Field(gt=0, description="USD cents payable.")
    live: bool = Field(default=False, description="Whether the purchase originated in live Stripe Checkout.")
    session: str | None = Field(default=None, description="Stripe Checkout session allowed to fulfill the intent.")


class PurchaseRepository:
    """Store unfulfilled intents and bind each to its provider session."""

    def __init__(self, db: Db) -> None:
        self._coll = db["credit_purchases"]

    async def create(self, scope: WorkspaceScope, purchase: Purchase) -> Purchase:
        """Record the pack terms before making the provider call."""
        if purchase.workspace_id != scope.workspace_id:
            raise ValueError("Purchase is outside this workspace.")
        try:
            await self._coll.insert_one(purchase.to_record())
        except DuplicateKeyError:
            existing = await self.get(scope, purchase.id)
            if existing is None:
                raise
            return existing
        return purchase

    async def bind(self, scope: WorkspaceScope, purchase_id: str, session: str) -> None:
        """Associate the session before handing the checkout URL to the customer."""
        result = await self._coll.update_one(
            {**scope.filter(), "_id": purchase_id, "session": {"$in": [None, session]}}, {"$set": {"session": session}}
        )
        if not result.matched_count:
            raise ValueError("The purchase already belongs to a different Checkout session.")

    async def get(self, scope: WorkspaceScope, purchase_id: str) -> Purchase | None:
        """Find a purchase inside the workspace identified by verified Stripe metadata."""
        row = await self._coll.find_one({**scope.filter(), "_id": purchase_id})
        return Purchase.model_validate(row) if row else None
