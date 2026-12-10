# pyright: strict
"""Grant complimentary scores to an existing workspace using the deployment's database credentials."""

import argparse
import asyncio
import sys
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from personascore.general.backend.store import Store, close_clients
from personascore.general.backend.store.wallet import BillingConflictError, Entry
from personascore.ontology.backend.ids import OrgId
from personascore.ontology.backend.scope import OrgScope


class GrantRequest(BaseModel):
    """The operator's durable record of a single complimentary grant."""

    workspace: OrgId = Field(description="Existing workspace receiving scores.")
    scores: int = Field(gt=0, le=2**53 - 1, description="Number of complimentary scores to add.")
    reference: UUID = Field(description="Stable grant reference to reuse on retry.")
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)] = Field(
        description="Operator note recorded in the ledger."
    )


async def grant_scores(store: Store, request: GrantRequest) -> Entry:
    """Credit one existing workspace once for a specific grant reference."""
    if await store.orgs.get(request.workspace) is None:
        raise LookupError(f"Workspace {request.workspace} was not found.")
    scope = OrgScope(request.workspace)
    await store.wallet.open(scope)
    entry = await store.wallet.post(
        scope, f"grant:{request.reference}", "grant", request.scores, grant_reason=request.reason
    )
    if entry.delta != request.scores or entry.grant_reason != request.reason:
        raise BillingConflictError("This reference already identifies a grant with different details.")
    return entry


async def _run(request: GrantRequest) -> None:
    try:
        store = Store()
        await store.wallet.ensure_indexes()
        entry = await grant_scores(store, request)
        sys.stdout.write(
            f"{entry.org_id} grant {request.reference}: +{entry.delta} scores, "
            f"balance after grant {entry.balance}, ledger entry #{entry.sequence}\n"
        )
    finally:
        await close_clients()


def main(argv: list[str] | None = None) -> int:
    """Run a grant in the operator environment and report its ledger position."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, help="Workspace ID from its app URL (org_…).")
    parser.add_argument("--scores", required=True, type=int, help="Positive number of scores to add.")
    parser.add_argument("--reference", required=True, help="Grant UUID. Reuse this when retrying.")
    parser.add_argument("--reason", required=True, help="Internal note for the ledger.")
    try:
        request = GrantRequest.model_validate(vars(parser.parse_args(argv)))
        asyncio.run(_run(request))
    except (ValidationError, LookupError, BillingConflictError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
