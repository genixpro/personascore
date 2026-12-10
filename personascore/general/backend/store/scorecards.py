# pyright: strict
"""Stable scorecard library entries and their immutable revisions.

An evaluation pins the exact revision used to grade it. Publishing a new revision leaves earlier criteria,
weights and anchors available to result history.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Collection, Sequence
from typing import Annotated, Literal, Self
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from pymongo import ASCENDING
from pymongo.errors import DuplicateKeyError

from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.enums import CardOrigin, CardTemplate, ScorecardSourceKind
from personascore.ontology.backend.ids import CommitteeId, PersonaId, ScorecardId, id_pattern
from personascore.ontology.backend.persona_reference import ListingId, PersonaReference, ProjectPersonaRef
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.stored import StoredId

COLLECTION = "scorecard_revisions"
SCORECARDS = "scorecards"
MAX_CRITERIA = 10
"""The most questions one card asks. More than this and a grader's attention, and a founder's, spreads too thin."""
CALIBRATED_SCORES = (0, 10, 20, 30, 40, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100)
"""The full rubric scale. Fifty is the first passing score."""
MAX_ANCHORS = len(CALIBRATED_SCORES)


class Anchor(BaseModel):
    """What a page looks like at one point on a criterion's scale."""

    model_config = ConfigDict(extra="ignore")

    score: int = Field(ge=0, le=100, description="The point on the 0 to 100 scale this describes.")
    text: str = Field(min_length=1, description="What the grader would see on a page that deserves this score.")


class Criterion(BaseModel):
    """One question a scorecard asks of a page, and how much its answer counts."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$", description='The criterion\'s name within its card: "proof".')
    title: str = Field(min_length=1, description="The name of the criterion.")
    weight: float = Field(
        gt=0, allow_inf_nan=False, description="How much the criterion counts in the card's total, relative to the others."
    )
    anchors: list[Anchor] = Field(
        min_length=2, max_length=MAX_ANCHORS, description="Reference points on the scale, lowest first."
    )

    @model_validator(mode="after")
    def _anchors_rise(self) -> Self:
        """Anchors run from low to high with no score repeated, so the scale reads one way."""
        scores = [a.score for a in self.anchors]
        if scores != sorted(set(scores)):
            raise ValueError(f"criterion {self.id}: anchors must rise, each at its own score")
        return self


def require_calibrated_scale(criteria: Sequence[Criterion]) -> None:
    """Validate the exact scale at the calibrated write boundary, while old revision reads stay valid."""
    if not criteria:
        raise ValueError("A scorecard needs at least one criterion")
    for criterion in criteria:
        if tuple(anchor.score for anchor in criterion.anchors) != CALIBRATED_SCORES:
            raise ValueError(f"{criterion.id}: expected all {len(CALIBRATED_SCORES)} scale points")
        if any(not anchor.text.strip() for anchor in criterion.anchors):
            raise ValueError(f"{criterion.id}: every scale point must describe a case")


class CalibrationAttempt(BaseModel):
    """Private diagnostics for one calibration round."""

    round: int = Field(ge=1, le=10, description="The candidate's round, starting at one.")
    score: float | None = Field(default=None, ge=0, le=100, description="The weighted meta grade, if available.")
    issues: list[str] = Field(default_factory=list[str], description="Code checks or grading errors for this round.")
    feedback: list[str] = Field(default_factory=list[str], description="What the meta grader suggested repairing.")


class CalibrationRecord(BaseModel):
    """Private provenance and outcome for a calibrated rubric revision."""

    policy: int = Field(ge=1, description="Version of the scale and code checks.")
    rubric_version: int = Field(ge=1, description="Revision of the hardcoded meta scorecard.")
    outcome: Literal["passed", "fallback", "unusable"] = Field(description="How calibration ended.")
    delivered_round: int | None = Field(default=None, description="Round used for the saved rubric, if there was one.")
    attempts: list[CalibrationAttempt] = Field(default_factory=list[CalibrationAttempt], description="Round diagnostics.")


class ScorecardAuthoringSource(BaseModel):
    """Optional persona or committee inputs used when authoring the scorecard."""

    model_config = ConfigDict(extra="ignore", use_enum_values=True)

    kind: ScorecardSourceKind = Field(default=ScorecardSourceKind.none, description="How this card was informed.")
    persona_ids: list[PersonaId] = Field(default_factory=list[PersonaId], description="Legacy project persona ids.")
    persona_refs: list[PersonaReference] = Field(default_factory=list, description="The selected source personas.")
    committee_id: CommitteeId | None = Field(default=None, description="The source committee, when selected.")

    @model_validator(mode="after")
    def _ids_match_kind(self) -> Self:
        """Chosen personas are at least one, each once; a committee source names its committee and only it."""
        if (self.kind == ScorecardSourceKind.committee) != (self.committee_id is not None):
            raise ValueError("a committee source, and only one, names the committee that judges")
        # Old clients can keep sending ids; downstream code always gets tagged references.
        if self.persona_refs:
            local = [ref.persona_id for ref in self.persona_refs if isinstance(ref, ProjectPersonaRef)]
            if self.persona_ids and self.persona_ids != local:
                raise ValueError("persona ids and references disagree")
            self.persona_ids = local
        else:
            self.persona_refs = [ProjectPersonaRef(kind="project", persona_id=pid) for pid in self.persona_ids]
        # Select exactly one source mode and keep each persona once.
        if self.kind == ScorecardSourceKind.personas:
            if not self.persona_refs:
                raise ValueError("choose a persona to inform this scorecard")
            if len(set(self.persona_refs)) != len(self.persona_refs):
                raise ValueError("a persona is chosen more than once")
        elif self.persona_refs:
            raise ValueError(f"a source of kind {self.kind} names no personas")
        return self


class SharedPersonaVersion(BaseModel):
    """Provenance for an approved shared profile used to author a revision."""

    listing_id: ListingId = Field(description="The originating approved listing.")
    snapshot_version: str = Field(description="The exact published version used.")
    name: str = Field(description="The published role title at that version.")


class CardContent(BaseModel):
    """Everything about a scorecard a founder can set: what a new revision may change, all of it at once."""

    model_config = ConfigDict(extra="ignore", use_enum_values=True)

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] = Field(
        description='What the card is called in the library: "Pricing page for buyers".'
    )
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = Field(
        default=None, description="What the card judges, in the founder's words. Shown to the grader as data."
    )
    authoring_source: ScorecardAuthoringSource = Field(
        default_factory=ScorecardAuthoringSource, description="The card's authoring source."
    )
    shared_versions: list[SharedPersonaVersion] = Field(default_factory=list, description="Shared authoring provenance.")
    template: CardTemplate | None = Field(
        default=None, description="The fixed template the card started from, if any. Its visit is told to the grader."
    )
    criteria: list[Criterion] = Field(
        min_length=1, max_length=MAX_CRITERIA, description="The questions asked, in the order they are shown."
    )
    archived: bool = Field(default=False, description="Hidden from the library and from scoring; its history stays.")
    calibration: CalibrationRecord | None = Field(default=None, description="Private provenance for this rubric.")

    @model_validator(mode="after")
    def _criteria_are_distinct(self) -> Self:
        """Each criterion appears once: a grade is matched to its criterion by id."""
        ids = [c.id for c in self.criteria]
        if len(ids) != len(set(ids)):
            raise ValueError("a scorecard's criteria need distinct ids")
        if self.calibration is not None:
            require_calibrated_scale(self.criteria)
        return self


class Scorecard(ProjectDocument):
    """The enduring scorecard library entry shared by its revisions."""

    id: Annotated[StoredId, id_pattern("scl")] = Field(description="Stable scorecard identifier.")
    name: str = Field(description="Name at first publication, used to allocate the scorecard address.")
    archived: bool = Field(default=False, description="Whether the scorecard is unavailable for new runs.")


class ScorecardArchive(BaseModel):
    """Availability update on a stable scorecard."""

    archived: bool = Field(description="Whether the scorecard is archived.")


class ScorecardRevision(ProjectDocument, CardContent):
    """One immutable revision of one scorecard. `created_at` is when this revision was written."""

    id: Annotated[StoredId, id_pattern("card")] = Field(description="The revision's id, stored as MongoDB's `_id`.")
    scorecard_id: ScorecardId = Field(description="Shared by every revision of this scorecard.")
    revision_number: int = Field(default=1, ge=1, description="Revision number within the scorecard.")
    origin: CardOrigin = Field(description="How the card's first revision was made.")

    def content(self) -> CardContent:
        """The founder's settings of this revision, to edit into the next one."""
        return CardContent.model_validate(self.model_dump(include=set(CardContent.model_fields)))


def _scorecard_id(key: str) -> str:
    """A scorecard_id id that is the same every time it is derived from the same key."""
    return f"scl_{uuid5(NAMESPACE_URL, key).hex}"


def revision_id(scope: ProjectScope, scorecard_id: str, revision_number: int) -> str:
    """Give each revision exactly one identity, even when two writers race."""
    return f"card_{uuid5(NAMESPACE_URL, f'{scope.workspace_id}/{scope.project_id}/{scorecard_id}/{revision_number}').hex}"


class ScorecardLibrary(ABC):
    """The revision operations provided by both storage adapters."""

    @abstractmethod
    async def current(self, scope: ProjectScope, scorecard_id: str) -> ScorecardRevision | None:
        """Read the latest revision of one scorecard_id."""

    @abstractmethod
    async def list_current(self, scope: ProjectScope, *, archived: bool = False) -> list[ScorecardRevision]:
        """List the latest revisions with the requested archive status."""

    @abstractmethod
    async def revise(self, scope: ProjectScope, base: ScorecardRevision, content: CardContent) -> ScorecardRevision | None:
        """Append to the current revision, or return None when another writer won."""

    @abstractmethod
    async def set_archived(self, scope: ProjectScope, scorecard_id: str, archived: bool) -> Scorecard | None:
        """Change scorecard availability without publishing a revision."""


class ScorecardRepository(ScopedRepository[ScorecardRevision], ScorecardLibrary):
    """Reads and writes a project's scorecards."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, COLLECTION, ScorecardRevision)
        self.entries = ScopedRepository(db, SCORECARDS, Scorecard)

    async def _record_scorecard(self, scope: ProjectScope, revision: ScorecardRevision) -> None:
        await self.entries.insert_once(
            scope,
            Scorecard(
                id=revision.scorecard_id,
                name=revision.name,
                archived=revision.archived,
                created_at=revision.created_at,
                workspace_id=scope.workspace_id,
                project_id=scope.project_id,
            ),
        )

    async def insert(self, scope: ProjectScope, doc: ScorecardRevision) -> ScorecardRevision:
        """Store an immutable revision and ensure its library identity exists."""
        inserted = await super().insert(scope, doc)
        await self._record_scorecard(scope, inserted)
        return inserted

    async def insert_once(self, scope: ProjectScope, doc: ScorecardRevision) -> ScorecardRevision:
        """Publish a deterministic first revision and its library identity on retry."""
        inserted = await super().insert_once(scope, doc)
        await self._record_scorecard(scope, inserted)
        return inserted

    async def ensure_indexes(self) -> None:
        """The scoped index, and one that finds a scorecard_id's newest revision."""
        await super().ensure_indexes()
        await self.entries.ensure_indexes()
        await self._coll.create_index(
            [
                ("workspace_id", ASCENDING),
                ("project_id", ASCENDING),
                ("scorecard_id", ASCENDING),
                ("revision_number", ASCENDING),
            ]
        )

    async def current(self, scope: ProjectScope, scorecard_id: str) -> ScorecardRevision | None:
        """The scorecard_id's newest revision, or None if there is no such scorecard in the project."""
        found = await self._coll.find_one(
            {**scope.filter(), "scorecard_id": scorecard_id}, sort=[("revision_number", -1), ("created_at", -1), ("_id", -1)]
        )
        if found is None:
            return None
        entry = await self.entries.get(scope, scorecard_id)
        return ScorecardRevision.model_validate(found | {"archived": entry.archived if entry else False})

    async def set_archived(self, scope: ProjectScope, scorecard_id: str, archived: bool) -> Scorecard | None:
        """Change library availability without publishing a new grading definition."""
        return await self.entries.update(scope, scorecard_id, ScorecardArchive(archived=archived))

    async def revision(self, scope: ProjectScope, scorecard_id: str, revision_number: int) -> ScorecardRevision | None:
        """Read the requested revision of a scorecard."""
        found = await self._coll.find_one(
            {**scope.filter(), "scorecard_id": scorecard_id, "revision_number": revision_number}
        )
        return ScorecardRevision.model_validate(found) if found else None

    async def revision_ids(self, scope: ProjectScope, scorecard_id: str) -> list[str]:
        """The id of every revision of the scorecard_id in the project, archived ones included; empty if there are none."""
        return [row["_id"] async for row in self._coll.find({**scope.filter(), "scorecard_id": scorecard_id}, {"_id": 1})]

    async def scorecard_ids_by_revision(self, scope: ProjectScope) -> dict[str, str]:
        """Every revision id in the project, mapped to its scorecard's scorecard_id."""
        rows = self._coll.find(scope.filter(), {"_id": 1, "scorecard_id": 1})
        return {row["_id"]: row["scorecard_id"] async for row in rows}

    async def list_current(self, scope: ProjectScope, *, archived: bool = False) -> list[ScorecardRevision]:
        """Each scorecard once, at its newest revision, oldest card first. Archived cards only when asked."""
        rows = await self._coll.aggregate(
            [
                {"$match": scope.filter()},
                {"$sort": {"revision_number": -1, "created_at": -1, "_id": -1}},
                {"$group": {"_id": "$scorecard_id", "record": {"$first": "$$ROOT"}, "since": {"$min": "$created_at"}}},
                {"$sort": {"since": 1, "_id": 1}},
            ]
        )
        entries = {entry.id: entry for entry in await self.entries.list(scope)}
        cards = [
            ScorecardRevision.model_validate(row["record"] | {"archived": entry.archived})
            async for row in rows
            if (entry := entries.get(row["_id"])) is not None
        ]
        return [c for c in cards if archived or not c.archived]

    async def for_persona(
        self, scope: ProjectScope, persona_id: str, committee_ids: Collection[str] = ()
    ) -> list[ScorecardRevision]:
        """The current cards informed by this persona or its committees.

        `committee_ids` are the committees the persona sits on; the caller reads them, so this repository stays
        within its own collection.
        """
        return [
            card
            for card in await self.list_current(scope)
            if persona_id in card.authoring_source.persona_ids
            or (card.authoring_source.committee_id is not None and card.authoring_source.committee_id in committee_ids)
        ]

    @staticmethod
    def template_scorecard_id(scope: ProjectScope, persona_id: str, template: CardTemplate) -> str:
        """Stable id for a persona's template scorecard."""
        return _scorecard_id(f"{scope.workspace_id}/{scope.project_id}/{persona_id}/{template}")

    @staticmethod
    def request_scorecard_id(scope: ProjectScope, request_id: str) -> str:
        """The scorecard_id of a card created by one request, so a retried request finds the card it already made."""
        return _scorecard_id(f"{scope.workspace_id}/{scope.project_id}/request/{request_id}")

    @staticmethod
    def revision_id_for(scope: ProjectScope, scorecard_id: str, revision_number: int) -> str:
        """A single Mongo primary key per revision makes racing creators and editors agree on one winner."""
        return revision_id(scope, scorecard_id, revision_number)

    async def create(
        self, scope: ProjectScope, request_id: str, content: CardContent, origin: CardOrigin
    ) -> ScorecardRevision:
        """Write a new scorecard's first revision, once per request id."""
        return await self.create_scorecard(scope, self.request_scorecard_id(scope, request_id), content, origin)

    async def create_scorecard(
        self, scope: ProjectScope, scorecard_id: str, content: CardContent, origin: CardOrigin
    ) -> ScorecardRevision:
        """Write the first revision of a scorecard_id chosen by the caller, or return it if it already exists."""
        card = ScorecardRevision(
            id=self.revision_id_for(scope, scorecard_id, 1),
            workspace_id=scope.workspace_id,
            project_id=scope.project_id,
            scorecard_id=scorecard_id,
            origin=origin,
            **content.model_dump(),
        )
        return await self.insert_once(scope, card)

    async def revise(self, scope: ProjectScope, base: ScorecardRevision, content: CardContent) -> ScorecardRevision | None:
        """Append a revision after `base`, only if `base` is still current. Racing appends contend for one key."""
        current = await self.current(scope, base.scorecard_id)
        if current is None or current.id != base.id:
            return None
        revision_number = base.revision_number + 1
        revised = ScorecardRevision(
            id=self.revision_id_for(scope, base.scorecard_id, revision_number),
            workspace_id=scope.workspace_id,
            project_id=scope.project_id,
            scorecard_id=base.scorecard_id,
            revision_number=revision_number,
            origin=base.origin,
            **content.model_dump(),
        )
        try:
            return await self.insert(scope, revised)
        except DuplicateKeyError:
            return None
