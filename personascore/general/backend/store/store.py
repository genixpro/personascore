# pyright: strict
"""Construct the application repositories over one configured database."""

from __future__ import annotations

import asyncio
import logging
import sqlite3

from psycopg import Error as PostgreSQLError
from pymongo import AsyncMongoClient
from pymongo.errors import PyMongoError, ServerSelectionTimeoutError

from personascore.general.backend.config import get_settings
from personascore.general.backend.events.log import EventLog
from personascore.general.backend.store.agent_connections import AgentConnections
from personascore.general.backend.store.api_keys import ApiKeys
from personascore.general.backend.store.api_requests import ApiRequests
from personascore.general.backend.store.cli_sessions import CliSessions
from personascore.general.backend.store.committees import CommitteeRepository
from personascore.general.backend.store.connection import document_database
from personascore.general.backend.store.database_types import Db, Doc
from personascore.general.backend.store.directory import DirectoryRepository
from personascore.general.backend.store.document_database import DocumentDatabase
from personascore.general.backend.store.documents import DocumentRepository
from personascore.general.backend.store.evaluations import ScorecardEvaluationRepository
from personascore.general.backend.store.formats import ContentFormatRepository
from personascore.general.backend.store.human_accounts import HumanAccounts
from personascore.general.backend.store.jobs import JobRepository
from personascore.general.backend.store.judges import JudgeRepository
from personascore.general.backend.store.llm_calls import LlmCallLog
from personascore.general.backend.store.loops import ImprovementLoopRepository
from personascore.general.backend.store.memberships import MembershipRepository
from personascore.general.backend.store.optimizations import CandidateRepository, ContentOptimizationRepository
from personascore.general.backend.store.persona_colors import PersonaColors
from personascore.general.backend.store.personas import PersonaRepository
from personascore.general.backend.store.projects import ProjectRepository
from personascore.general.backend.store.purchases import PurchaseRepository
from personascore.general.backend.store.research import ResearchRepository
from personascore.general.backend.store.score_runs import ScoreRunRepository
from personascore.general.backend.store.scorecard_avatars import ScorecardAvatarRepository
from personascore.general.backend.store.scorecards import ScorecardRepository
from personascore.general.backend.store.scoring_evidence import ScoringEvidenceRepository
from personascore.general.backend.store.sids import SidRepository
from personascore.general.backend.store.suggestions import (
    PersonaSuggestionSetRepository,
    ProductAnalysisRepository,
    ScorecardDraftRepository,
)
from personascore.general.backend.store.task_deliveries import DurableTaskQueue
from personascore.general.backend.store.teams import Teams
from personascore.general.backend.store.users import UserRepository
from personascore.general.backend.store.wallet import QuoteRepository, WalletRepository
from personascore.general.backend.store.workspaces import WorkspaceRepository
from personascore.general.backend.work.leases import Leases

# An async client belongs to the event loop it is first used on, so keep one per loop.
# Keyed by (uri, id of the loop). Tests, the worker's asyncio.run and the server each run their own loop, and a
# client used from a loop other than its own fails.
_clients: dict[tuple[str, int], AsyncMongoClient[Doc]] = {}


def _client(uri: str) -> AsyncMongoClient[Doc]:
    """The client for `uri` on the running loop, created on first use."""
    key = (uri, id(asyncio.get_running_loop()))
    if key not in _clients:
        # tz_aware: datetimes come back as aware UTC values. Without it pymongo returns naive datetimes, and comparing
        # them with the aware `now()` the app writes would raise TypeError.
        _clients[key] = AsyncMongoClient[Doc](uri, tz_aware=True)
    return _clients[key]


def get_db() -> Db:
    """The application database. Call from inside a running event loop."""
    s = get_settings()
    if s.selected_record_store_backend != "mongodb":
        return document_database(s)
    return _client(s.mongodb_uri)[s.mongodb_db]


async def database_ready() -> bool:
    """Probe the shared primary connection within Cloud Run's HTTP probe deadline."""
    try:
        async with asyncio.timeout(2):
            db = get_db()
            if isinstance(db, DocumentDatabase):
                await db.ping()
            else:
                await db.command("ping")
    except (TimeoutError, OSError, ValueError, PyMongoError, sqlite3.Error, PostgreSQLError):
        return False
    return True


async def close_clients() -> None:
    """Close the clients opened on the current event loop (at shutdown)."""
    loop_id = id(asyncio.get_running_loop())
    for key in [k for k in _clients if k[1] == loop_id]:
        await _clients.pop(key).close()


class Store:
    """The data-access facade for one database: a repository per collection.

    Cheap to construct (the client is shared per loop), so request handlers and tasks make one each. Pass `db` to
    work on another database, as the tests do with their per-session database.
    """

    def __init__(self, db: Db | None = None) -> None:
        self.db = db if db is not None else get_db()
        # Who has signed in, and the tenants: workspaces, who belongs to them, and their projects.
        self.agent_connections = AgentConnections(self.db)
        self.cli_sessions = CliSessions(self.db)
        self.api_keys = ApiKeys(self.db)
        self.api_requests = ApiRequests(self.db)
        self.teams = Teams(self.db)
        self.sids = SidRepository(self.db)
        self.human_accounts = HumanAccounts(self.db)
        self.task_deliveries = DurableTaskQueue(self.db)
        # Human sessions and worker deliveries are installation-scoped. Project records stay scoped below.
        self.users = UserRepository(self.db)
        self.workspaces = WorkspaceRepository(self.db)
        self.memberships = MembershipRepository(self.db)
        self.projects = ProjectRepository(self.db)
        # What a project holds, each collection scoped to its project (scoped.py).
        self.persona_colors = PersonaColors(self.db)
        self.personas = PersonaRepository(self.db, self.persona_colors)
        # Named groups of a project's personas who judge together (committees.py).
        self.committees = CommitteeRepository(self.db)
        self.directory = DirectoryRepository(self.db)
        self.research = ResearchRepository(self.db)
        # What the model proposed and the user has yet to accept (suggestions.py).
        self.product_analyses = ProductAnalysisRepository(self.db)
        self.persona_suggestion_sets = PersonaSuggestionSetRepository(self.db)
        self.scorecard_drafts = ScorecardDraftRepository(self.db)
        self.documents = DocumentRepository(self.db)
        self.scoring_evidence = ScoringEvidenceRepository(self.db)
        self.scorecards = ScorecardRepository(self.db)
        # The icon each scorecard is recognised by, one per scorecard_id (scorecard_avatars.py).
        self.scorecard_avatars = ScorecardAvatarRepository(self.db)
        self.scorecard_evaluations = ScorecardEvaluationRepository(self.db)
        self.score_runs = ScoreRunRepository(self.db)
        # Improvement goals have a lifecycle independent of grading jobs.
        self.improvement_loops = ImprovementLoopRepository(self.db)
        # What a piece of content is made of, saved to optimize with again (formats.py).
        self.content_formats = ContentFormatRepository(self.db)
        # Rounds of candidates written to a format and judged with scorecards (optimizations.py).
        self.content_optimizations = ContentOptimizationRepository(self.db)
        self.candidates = CandidateRepository(self.db)
        self.jobs = JobRepository(self.db)
        self.purchases = PurchaseRepository(self.db)
        self.judges = JudgeRepository(self.db)
        self.wallet = WalletRepository(self.db)
        self.quotes = QuoteRepository(self.db)
        # The per-project "this changed" log browsers follow (see personascore.general.backend.events.log).
        self.events = EventLog(self.db)
        # Who is working on what (see personascore.general.backend.work.leases).
        self.leases = Leases(self.db)
        # The log of model calls, for cost and failure tracing.
        self.llm_calls = LlmCallLog(self.db)

    async def ensure_indexes(self) -> None:
        """Create every index the app relies on.

        Idempotent (create_index is a no-op for an index that exists), so the API and every worker call it at start.
        Each repository declares its own collection's indexes, so a collection's queries and indexes live together.
        """
        # Each driver selection window already waits for a primary. Direct VPC egress on a
        # newly started worker can take longer. Retry only this idempotent startup operation.
        for attempt in range(3):
            try:
                await self._ensure_indexes()
                return
            except ServerSelectionTimeoutError:
                if attempt == 2:
                    raise
                logging.getLogger(__name__).warning("Waiting for MongoDB primary during startup")

    async def _ensure_indexes(self) -> None:
        """Apply the complete index set once, propagating any error to the startup policy."""
        await self.agent_connections.ensure_indexes()
        await self.cli_sessions.ensure_indexes()
        await self.api_keys.ensure_indexes()
        await self.api_requests.ensure_indexes()
        await self.human_accounts.ensure_indexes()
        await self.wallet.ensure_indexes()
        await self.quotes.ensure_indexes()
        await self.sids.ensure_indexes()
        await self.workspaces.ensure_indexes()
        await self.memberships.ensure_indexes()
        await self.teams.ensure_indexes()
        await self.projects.ensure_indexes()
        for scoped in (
            self.personas,
            self.committees,
            self.scoring_evidence,
            self.documents,
            self.scorecards,
            self.scorecard_avatars,
            self.scorecard_evaluations,
            self.score_runs,
            self.improvement_loops,
            self.content_formats,
            self.content_optimizations,
            self.candidates,
            self.jobs,
        ):
            await scoped.ensure_indexes()
        await self.persona_colors.ensure_indexes()
        await self.directory.ensure_indexes()
        await self.research.ensure_indexes()
        await self.product_analyses.ensure_indexes()
        await self.persona_suggestion_sets.ensure_indexes()
        await self.scorecard_drafts.ensure_indexes()
        await self.llm_calls.ensure_indexes()
        await self.events.ensure_indexes()
        await self.leases.ensure_indexes()
        await self.task_deliveries.ensure_indexes()
