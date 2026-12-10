# pyright: strict
"""Local terminal access to the installation, with the web application's identity and membership checks."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, cast

from personascore.general.backend.config import get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.contracts import ProjectRecords
from personascore.general.backend.store.projects import Product
from personascore.general.backend.store.scoped import ProjectDocument
from personascore.general.backend.store.scorecards import CardContent, Scorecard
from personascore.general.backend.tenancy.auth import User, human_user
from personascore.general.backend.tenancy.scope import ensure_personal_org, load_project_access
from personascore.general.backend.terminal_workspace import Workspace
from personascore.general.backend.work.jobs import expire_lost_jobs
from personascore.general.backend.work.queue import LocalQueue, enqueue, get_queue
from personascore.ontology.backend.enums import CardOrigin, JobState
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.scope import OrgScope
from personascore.scorecards.backend.drafts import resolve_authoring_inputs
from personascore.scorecards.backend.runs import TASK
from personascore.workspace.backend.projects import ProjectCapReachedError, create_project
from personascore.workspace.backend.schemas import ProductUpdate, ProjectCreate

if TYPE_CHECKING:
    from personascore.general.backend.llm.calls import LlmCall
    from personascore.general.backend.store.jobs import Job
    from personascore.general.backend.store.projects import Project
    from personascore.general.backend.store.scorecards import ScorecardRepository
    from personascore.ontology.backend.scope import ProjectScope


def card_origin(card: CardContent) -> CardOrigin:
    """Classify a portable scorecard consistently when adding it or pinning it for a job."""
    if card.calibration is not None:
        return CardOrigin.described
    return CardOrigin.template if card.template else CardOrigin.blank


@dataclass(frozen=True)
class Installation:
    """The local developer and the configured data store."""

    store: Store
    user: User

    @classmethod
    async def open(cls) -> Installation:
        """Open configured storage only for an explicitly configured local identity."""
        settings = get_settings()
        if settings.env != "local" or not settings.auth_dev_user:
            raise ValueError("Set ENV=local and AUTH_DEV_USER to use installation data from the CLI.")
        store = Store()
        await store.ensure_indexes()
        return cls(store, await human_user(None, settings, store))

    async def create(self, name: str, product: Product) -> Project:
        """Use the personal organization and the same project cap as the web application."""
        product = Product.model_validate(ProductUpdate.model_validate(product.model_dump()).model_dump())
        org = await ensure_personal_org(self.user, self.store)
        scope = OrgScope(org.id)
        body = ProjectCreate(name=name, brief=product.brief, product_url=product.url)
        try:
            project = await create_project(self.store, get_settings(), scope, self.user.uid, body)
        except ProjectCapReachedError as error:
            raise ValueError("This workspace has reached its project limit.") from error
        # Project creation accepts the name, URL and brief. Keep additional imported fields on the same record.
        if project.product != product:
            project = await self.store.projects.set_product(scope, project.id, product)
            if project is None:
                raise ValueError("Project was deleted while saving its brief.")
        return project

    async def projects(self) -> list[Project]:
        """List projects across the caller's own memberships."""
        await ensure_personal_org(self.user, self.store)
        memberships = await self.store.memberships.for_user(self.user.uid)
        return [project for member in memberships for project in await self.store.projects.list(OrgScope(member.org_id))]


@dataclass(frozen=True)
class InstalledProject(Installation):
    """A project after the web tenancy layer has checked the local user's membership."""

    project: Project

    @property
    def scorecards(self) -> ScorecardRepository:
        """The shared, revision-aware scorecard library."""
        return self.store.scorecards

    def scope(self, project_id: str) -> ProjectScope:
        """Accept the underlying project ID after membership resolution."""
        if project_id != self.project.id:
            raise ValueError("Project does not match the selected project.")
        return self.project.scope

    def records[M: ProjectDocument](self, name: str, model: type[M]) -> ProjectRecords[M]:
        """Resolve the CLI's named, typed inventories to their canonical project repositories."""
        repositories = {
            "personas": self.store.personas,
            "committees": self.store.committees,
            "research": self.store.research,
            "scorecards": self.store.scorecards,
            "formats": self.store.formats,
            "loops": self.store.loops,
        }
        repository = repositories.get(name)
        if repository is None:
            raise ValueError(f"No installation inventory for {model.__name__}.")
        return cast("ProjectRecords[M]", repository)

    async def publish_card(self, card: CardContent, *, reuse_import: bool = False) -> Scorecard:
        """Pin a portable rubric once for jobs; explicit library additions each start their own lineage."""
        card = await self.validate_card(card)
        scope = self.project.scope
        if reuse_import:
            # Hash validated content, including resolved source versions. JSON key order and paths are immaterial.
            canonical = json.dumps(card.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode()
            request_id = f"file:{sha256(canonical).hexdigest()}"
            lineage = self.scorecards.request_lineage(scope, request_id)
            existing = await self.scorecards.get(scope, self.scorecards.version_id(scope, lineage, 1))
            if existing is not None:
                return existing
        else:
            request_id = new_id("request")
        # The repository's deterministic insert also covers two concurrent first imports.
        created = await self.scorecards.create(scope, request_id, card, card_origin(card))
        await self.store.events.append(self.project.id, ["scorecards"])
        return created

    async def validate_card(self, card: CardContent) -> CardContent:
        """Bind authoring sources to this project and refresh any shared version pins."""
        inputs = await resolve_authoring_inputs(self.store, self.project.scope, card.source)
        return card.model_copy(update={"shared_versions": inputs.shared_versions})

    async def record_call(self, call: LlmCall) -> None:
        """Keep provider usage visible to the installation."""
        if (call.org_id, call.project_id) != (self.project.org_id, self.project.id):
            raise ValueError("Provider call is outside the selected project.")
        await self.store.llm_calls.record(call)

    async def wait(self, job: Job) -> None:
        """Keep the local worker event loop alive until this command's job finishes."""
        # A CLI process has no web lifespan sweeper. Resume delayed batches and expire interrupted jobs here.
        next_check = asyncio.get_running_loop().time() + 60
        while job.active:
            await asyncio.sleep(0.5)
            current = asyncio.get_running_loop().time()
            if current >= next_check:
                next_check = current + 60
                await expire_lost_jobs(self.store, self.project.scope)
                if job.batch_deadline and isinstance(get_queue(), LocalQueue):
                    await enqueue(TASK, {**self.project.scope.filter(), "run_id": job.subject_id}, dedupe=f"{job.id}-retry")
            # Read fresh state after the worker or the expiry sweep has had a chance to finish.
            latest = await self.store.jobs.get(self.project.scope, job.id)
            if latest is None:
                raise ValueError("The job was deleted while running.")
            job = latest
        # Final job state is written before wallet settlement, the last event, and lease release.
        queue = get_queue()
        if isinstance(queue, LocalQueue):
            await queue.finish_active()
        if job.state != JobState.done:
            raise ValueError(job.error or "The job failed.")


async def open_project(directory: Path | None, project_id: str) -> Workspace | InstalledProject:
    """An explicit directory selects portable storage, otherwise authorize the installation project."""
    if directory is not None:
        return Workspace.open(directory)
    installation = await Installation.open()
    project = (await load_project_access(project_id, installation.user, installation.store)).project
    return InstalledProject(installation.store, installation.user, project)
