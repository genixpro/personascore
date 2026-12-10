# pyright: strict
"""Persistent SID reservations, including the identities of deleted records."""

from datetime import datetime
from urllib.parse import urlsplit

from pymongo.errors import DuplicateKeyError

from personascore.general.backend.store.database_types import Db, Doc
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.sids import SidKind, make_slug

COLLECTION = "semantic_ids"


class SidRepository:
    """Keep one name per target and one target per name across concurrent writers."""

    def __init__(self, db: Db) -> None:
        self._coll = db[COLLECTION]

    async def ensure_indexes(self) -> None:
        """Install both uniqueness constraints before the API and workers accept requests."""
        await self._coll.create_index([("namespace", 1), ("slug", 1)], unique=True)
        await self._coll.create_index([("namespace", 1), ("target", 1)], unique=True)

    @staticmethod
    def _namespace(scope: WorkspaceScope | ProjectScope, kind: SidKind) -> str:
        """Global names are separate by kind. Object names include the complete tenant scope."""
        if kind in {SidKind.workspace, SidKind.project}:
            return kind.value
        if not isinstance(scope, ProjectScope):
            raise ValueError("Project resources require a project scope")
        return f"{scope.workspace_id}/{scope.project_id}/{kind}"

    async def name(self, scope: WorkspaceScope | ProjectScope, kind: SidKind, target: str) -> str | None:
        """Return a target's existing name, even when the record itself has been deleted."""
        row = await self._coll.find_one(
            {**scope.filter(), "namespace": self._namespace(scope, kind), "target": target}, {"slug": 1}
        )
        return str(row["slug"]) if row else None

    async def reserve(self, scope: WorkspaceScope | ProjectScope, kind: SidKind, target: str, label: str) -> str:
        """Assign the first available name. Duplicate writes return the original assignment."""
        existing = await self.name(scope, kind, target)
        if existing:
            return existing
        namespace = self._namespace(scope, kind)
        attempt = 1
        while True:
            slug = make_slug(kind, label, attempt)
            row: Doc = {**scope.filter(), "namespace": namespace, "target": target, "slug": slug}
            try:
                await self._coll.insert_one(row)
            # The conflict can be this target winning a retry or a different target taking the name.
            except DuplicateKeyError:
                existing = await self.name(scope, kind, target)
                if existing:
                    return existing
                attempt += 1
            else:
                return slug

    async def resolve(self, scope: WorkspaceScope | ProjectScope, kind: SidKind, slug: str) -> str | None:
        """Look up a name only within a caller's established reach."""
        row = await self._coll.find_one(
            {**scope.filter(), "namespace": self._namespace(scope, kind), "slug": slug}, {"target": 1}
        )
        return str(row["target"]) if row else None

    async def locate(self, kind: SidKind, slug: str) -> str | None:
        """Find a root target for tenancy to check membership before returning it."""
        if kind not in {SidKind.workspace, SidKind.project}:
            raise ValueError("Only workspace and project slugs are global")
        row = await self._coll.find_one({"namespace": kind.value, "slug": slug}, {"target": 1})
        return str(row["target"]) if row else None


# These are explicit because embedded citation keys and other opaque tokens have no global identity.
COLLECTION_KINDS = {
    "workspaces": SidKind.workspace,
    "projects": SidKind.project,
    "personas": SidKind.persona,
    "committees": SidKind.committee,
    "scorecards": SidKind.scorecard,
    "scorecard_drafts": SidKind.draft,
    "improvements": SidKind.improvement,
    "score_runs": SidKind.run,
    "scoring_evidence": SidKind.evidence,
    "scorecard_evaluations": SidKind.evaluation,
    "jobs": SidKind.job,
    "persona_research_reports": SidKind.research,
    "product_analyses": SidKind.analysis,
    "persona_suggestion_sets": SidKind.suggestions,
}


def _hostname(address: str) -> str | None:
    """Extract browser-safe context even from a failed legacy capture."""
    try:
        return urlsplit(address).hostname
    except ValueError:
        return None


def identity(collection: str, row: Doc) -> tuple[SidKind, str, str]:
    """Derive the namespace, logical target and initial label from a persisted record."""
    kind = COLLECTION_KINDS[collection]
    target = str(row.get("scorecard_id") or row["_id"]) if kind == SidKind.scorecard else str(row["_id"])
    label = row.get("name") or row.get("title") or row.get("goal")
    if not label:
        host = _hostname(str(row.get("url") or ""))
        date = row.get("created_at")
        day = date.date().isoformat() if isinstance(date, datetime) else ""
        label = " ".join(filter(None, (str(row.get("kind") or kind), host, day)))
    return kind, target, str(label)


async def register(registry: SidRepository, collection: str, row: Doc) -> str:
    """Mint the semantic reference used for a persisted record."""
    kind, target, label = identity(collection, row)
    if kind == SidKind.workspace:
        scope = WorkspaceScope(str(row["_id"]))
    elif kind == SidKind.project:
        scope = WorkspaceScope(str(row["workspace_id"]))
    else:
        scope = ProjectScope(str(row["workspace_id"]), str(row["project_id"]))
    return await registry.reserve(scope, kind, target, label)


# Storage identifiers and semantic references have different formats.
STORAGE_ID_KINDS = {
    "workspace": SidKind.workspace,
    "proj": SidKind.project,
    "per": SidKind.persona,
    "com": SidKind.committee,
    "card": SidKind.scorecard,
    "scl": SidKind.scorecard,
    "scd": SidKind.draft,
    "imp": SidKind.improvement,
    "run": SidKind.run,
    "evd": SidKind.evidence,
    "eval": SidKind.evaluation,
    "job": SidKind.job,
    "res": SidKind.research,
    "pan": SidKind.analysis,
    "sug": SidKind.suggestions,
}


def storage_id_kind(value: str) -> SidKind | None:
    """Recognize a storage ID without confusing it with a canonical route segment."""
    prefix, sep, suffix = value.partition("_")
    return STORAGE_ID_KINDS.get(prefix) if sep and suffix else None
