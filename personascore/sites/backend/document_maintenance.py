# pyright: strict
"""Bounded cleanup, preparation recovery and historical first-page migration."""

import asyncio

from personascore.general.backend.store import Store, get_files
from personascore.general.backend.store.documents import Document
from personascore.general.backend.work import enqueue, sweeper
from personascore.ontology.backend import now
from personascore.sites.backend.capture import scoring_evidence_folder
from personascore.sites.backend.document_intake import TASK, evidence_id_for_document, object_path, quarantine
from personascore.sites.backend.documents import pdf_cover


@sweeper
async def backfill_covers() -> None:
    """Use only retained evidence so a historical evaluation can never show a newer site revision."""
    store, files = Store(), get_files()
    async with store.leases.hold("maintenance:history-covers") as held:
        if held is None:
            return
        for item in await store.scoring_evidence.missing_covers():
            scope = item.scope
            if not item.pdf_path or not await files.exists(item.pdf_path):
                await store.scoring_evidence.finish_cover(scope, item.id, None)
                continue
            # These PDFs were printed by the trusted capture browser from photographed frames.
            try:
                image = await asyncio.to_thread(pdf_cover, await files.get_bytes(item.pdf_path))
            except ValueError:
                await store.scoring_evidence.finish_cover(scope, item.id, None)
                continue
            path = scoring_evidence_folder(scope, item.id) + "cover.webp"
            await files.put_bytes(path, image, "image/webp")
            await store.score_runs.mark_cover(scope, item.id)
            await store.scoring_evidence.finish_cover(scope, item.id, path)


async def _revisit(store: Store, stale: Document) -> None:
    scope = stale.scope
    async with store.leases.hold(f"document:{stale.id}") as held:
        if held is None:
            return
        row = await store.documents.get(scope, stale.id)
        if not row or row.state != stale.state:
            return
        if row.state == "preparing" and (now() - row.created_at).total_seconds() < 86400:
            # Requeue with a new time slot when a worker died after the original delivery.
            slot = int(now().timestamp()) // 300
            await enqueue(TASK, {**scope.filter(), "document_id": row.id}, dedupe=f"{row.id}-{slot}")
            return
        evidence_id = evidence_id_for_document(row.id)
        if await store.score_runs.uses_evidence(scope, evidence_id):
            await store.documents.retain(scope, row.id)
            return
        # The same lease guards document scoring and expiration.
        await quarantine().delete_tree(object_path(scope, row.id).rsplit("/", 1)[0] + "/")
        await get_files().delete_tree(scoring_evidence_folder(scope, evidence_id))
        await store.scoring_evidence.delete(scope, evidence_id)
        await store.documents.delete(scope, row.id)


@sweeper
async def maintain_uploads() -> None:
    """Keep unclaimed originals private for one day and retry interrupted preparation."""
    store = Store()
    for stale in await store.documents.maintenance_batch():
        await _revisit(store, stale)
