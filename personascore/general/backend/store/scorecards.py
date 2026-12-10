# pyright: strict
"""Scorecards: the `Scorecard` model and its repository, `store.scorecards`, for the `scorecards` collection.

A scorecard is what a page is judged by: its questions, each with a weight and anchors that say what a low,
middling and high answer looks like. Its optional source records which personas or committee informed its criteria.

Every document is one immutable revision. Revisions of one scorecard share a `lineage`; the newest is current.
An evaluation points at the exact revision it was graded against, so its result means the same thing after any
later edit, including edits to the questions themselves.

Before scorecards stood alone, each card belonged to one persona (`persona_id`) and had no lineage, name, source
or origin. Such documents still load (`_upgrade_legacy`), and the repository writes the missing fields once per
project (`upgrade`) so its lineage queries see them.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Collection, Mapping, Sequence
from typing import Annotated, Any, Literal, Self, cast
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from pymongo import ASCENDING
from pymongo.errors import DuplicateKeyError

from personascore.general.backend.store.mongo import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.enums import CardOrigin, CardTemplate, ScorecardSourceKind
from personascore.ontology.backend.ids import CommitteeId, PersonaId, ScorecardLineageId, id_pattern
from personascore.ontology.backend.persona_reference import ListingId, PersonaReference, ProjectPersonaRef
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.stored import StoredId

COLLECTION = "scorecards"
MAX_CRITERIA = 10
"""The most questions one card asks. More than this and a grader's attention, and a founder's, spreads too thin."""
CALIBRATED_SCORES = (0, 10, 20, 30, 40, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100)
"""The full rubric scale. Fifty is the first passing score."""
MAX_ANCHORS = len(CALIBRATED_SCORES)
LEGACY_NAME = "First impression"
"""The name a card written for one persona is given: every such card used the first-impression template."""


class Anchor(BaseModel):
    """What a page looks like at one point on a criterion's scale."""

    model_config = ConfigDict(extra="ignore")

    score: int = Field(ge=0, le=100, description="The point on the 0 to 100 scale this describes.")
    text: str = Field(min_length=1, description="What the grader would see on a page that deserves this score.")


class Criterion(BaseModel):
    """One question a scorecard asks of a page, and how much its answer counts."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$", description='The criterion\'s name within its card: "proof".')
    question: str = Field(min_length=1, description="The criterion title, or the original question on an earlier revision.")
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


class ScorecardSource(BaseModel):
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
    version: str = Field(description="The exact published version used.")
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
    source: ScorecardSource = Field(default_factory=ScorecardSource, description="The card's authoring source.")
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


class Scorecard(ProjectDocument, CardContent):
    """One immutable revision of one scorecard. `created_at` is when this revision was written."""

    id: Annotated[StoredId, id_pattern("card")] = Field(description="The revision's id, stored as MongoDB's `_id`.")
    lineage: ScorecardLineageId = Field(description="Shared by every revision of this scorecard.")
    version: int = Field(default=1, ge=1, description="Revision within the lineage; legacy cards are revision one.")
    origin: CardOrigin = Field(description="How the card's first revision was made.")

    @model_validator(mode="before")
    @classmethod
    def _upgrade_legacy(cls, data: object) -> object:
        """A card stored for one persona loads as a card that persona judges (module docstring)."""
        if not isinstance(data, Mapping):
            return data
        document = cast("Mapping[str, Any]", data)
        if "lineage" not in document and "persona_id" in document:
            return {**document, **legacy_fields(document)}
        # Explicit old audiences are authoring sources. The former whole-project audience has no source.
        if "source" not in document:
            former = document.get("audience")
            if isinstance(former, Mapping):
                source = cast("Mapping[str, object]", former)
                if source.get("kind") in {"personas", "committee"}:
                    return {**document, "source": source}
        return document

    def content(self) -> CardContent:
        """The founder's settings of this revision, to edit into the next one."""
        return CardContent.model_validate(self.model_dump(include=set(CardContent.model_fields)))


def _lineage(key: str) -> str:
    """A lineage id that is the same every time it is derived from the same key."""
    return f"scl_{uuid5(NAMESPACE_URL, key).hex}"


def legacy_fields(document: Mapping[str, Any]) -> dict[str, Any]:
    """The fields a card stored for one persona lacks, derived from its persona and template alone."""
    scope = ProjectScope(org_id=document["org_id"], project_id=document["project_id"])
    template = CardTemplate(document.get("template") or CardTemplate.first_impression)
    return {
        "lineage": ScorecardRepository.legacy_lineage(scope, document["persona_id"], template),
        "name": LEGACY_NAME,
        "source": {"kind": ScorecardSourceKind.personas.value, "persona_ids": [document["persona_id"]]},
        "origin": CardOrigin.migrated.value,
        "template": template.value,
    }


def revision_id(scope: ProjectScope, lineage: str, version: int) -> str:
    """Give each version exactly one identity, even when two writers race."""
    return f"card_{uuid5(NAMESPACE_URL, f'{scope.org_id}/{scope.project_id}/{lineage}/{version}').hex}"


class ScorecardLibrary(ABC):
    """The revision operations provided by both storage adapters."""

    @abstractmethod
    async def current(self, scope: ProjectScope, lineage: str) -> Scorecard | None:
        """Read the latest revision of one lineage."""

    @abstractmethod
    async def list_current(self, scope: ProjectScope, *, archived: bool = False) -> list[Scorecard]:
        """List the latest revisions with the requested archive status."""

    @abstractmethod
    async def revise(self, scope: ProjectScope, base: Scorecard, content: CardContent) -> Scorecard | None:
        """Append to the current revision, or return None when another writer won."""


class ScorecardRepository(ScopedRepository[Scorecard], ScorecardLibrary):
    """Reads and writes a project's scorecards."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, COLLECTION, Scorecard)

    async def ensure_indexes(self) -> None:
        """The scoped index, and one that finds a lineage's newest revision."""
        await super().ensure_indexes()
        await self._coll.create_index(
            [("org_id", ASCENDING), ("project_id", ASCENDING), ("lineage", ASCENDING), ("version", ASCENDING)]
        )

    async def upgrade(self, scope: ProjectScope) -> None:
        """Write the lineage and source into the project's legacy cards, once.

        Conditional writes let concurrent readers, or an interrupted upgrade, resume without harm: each sets
        fields derived only from the document itself, and only where the lineage is still missing.
        """
        missing = {**scope.filter(), "lineage": None}
        async for row in self._coll.find(missing, {"org_id": 1, "project_id": 1, "persona_id": 1, "template": 1}):
            if "persona_id" in row:
                await self._coll.update_one({"_id": row["_id"], **missing}, {"$set": legacy_fields(row)})

    async def current(self, scope: ProjectScope, lineage: str) -> Scorecard | None:
        """The lineage's newest revision, or None if there is no such scorecard in the project."""
        await self.upgrade(scope)
        # Legacy cards lack a revision. Preserve their chronological order, with a stable tie-break for the same ms.
        found = await self._coll.find_one(
            {**scope.filter(), "lineage": lineage}, sort=[("version", -1), ("created_at", -1), ("_id", -1)]
        )
        return Scorecard.model_validate(found) if found else None

    async def revision(self, scope: ProjectScope, lineage: str, version: int) -> Scorecard | None:
        """Read one revision, preserving the legacy tie-break when rows share a version."""
        await self.upgrade(scope)
        # Cards from before versioning read as revision one in the stored model.
        versions = {"version": version} if version != 1 else {"version": {"$in": [1, None]}}
        found = await self._coll.find_one(
            {**scope.filter(), "lineage": lineage, **versions}, sort=[("created_at", -1), ("_id", -1)]
        )
        return Scorecard.model_validate(found) if found else None

    async def revision_ids(self, scope: ProjectScope, lineage: str) -> list[str]:
        """The id of every revision of the lineage in the project, archived ones included; empty if there are none."""
        await self.upgrade(scope)
        return [row["_id"] async for row in self._coll.find({**scope.filter(), "lineage": lineage}, {"_id": 1})]

    async def lineages(self, scope: ProjectScope) -> dict[str, str]:
        """Every revision id in the project, mapped to its scorecard's lineage."""
        await self.upgrade(scope)
        rows = self._coll.find(scope.filter(), {"_id": 1, "lineage": 1})
        return {row["_id"]: row["lineage"] async for row in rows}

    async def list_current(self, scope: ProjectScope, *, archived: bool = False) -> list[Scorecard]:
        """Each scorecard once, at its newest revision, oldest card first. Archived cards only when asked."""
        await self.upgrade(scope)
        rows = await self._coll.aggregate(
            [
                {"$match": scope.filter()},
                {"$sort": {"version": -1, "created_at": -1, "_id": -1}},
                {"$group": {"_id": "$lineage", "record": {"$first": "$$ROOT"}, "since": {"$min": "$created_at"}}},
                {"$sort": {"since": 1, "_id": 1}},
            ]
        )
        cards = [Scorecard.model_validate(row["record"]) async for row in rows]
        return [c for c in cards if archived or not c.archived]

    async def for_persona(
        self, scope: ProjectScope, persona_id: str, committee_ids: Collection[str] = ()
    ) -> list[Scorecard]:
        """The current cards informed by this persona or its committees.

        `committee_ids` are the committees the persona sits on; the caller reads them, so this repository stays
        within its own collection.
        """
        return [
            card
            for card in await self.list_current(scope)
            if persona_id in card.source.persona_ids
            or (card.source.committee_id is not None and card.source.committee_id in committee_ids)
        ]

    @staticmethod
    def legacy_lineage(scope: ProjectScope, persona_id: str, template: CardTemplate) -> str:
        """The lineage of the card a persona was given before cards stood alone. All its revisions share it."""
        return _lineage(f"{scope.org_id}/{scope.project_id}/{persona_id}/{template}")

    @staticmethod
    def request_lineage(scope: ProjectScope, request_id: str) -> str:
        """The lineage of a card created by one request, so a retried request finds the card it already made."""
        return _lineage(f"{scope.org_id}/{scope.project_id}/request/{request_id}")

    @staticmethod
    def version_id(scope: ProjectScope, lineage: str, version: int) -> str:
        """A single Mongo primary key per revision makes racing creators and editors agree on one winner."""
        return revision_id(scope, lineage, version)

    async def create(self, scope: ProjectScope, request_id: str, content: CardContent, origin: CardOrigin) -> Scorecard:
        """Write a new scorecard's first revision, once per request id."""
        return await self.create_lineage(scope, self.request_lineage(scope, request_id), content, origin)

    async def create_lineage(self, scope: ProjectScope, lineage: str, content: CardContent, origin: CardOrigin) -> Scorecard:
        """Write the first revision of a lineage chosen by the caller, or return it if it already exists."""
        card = Scorecard(
            id=self.version_id(scope, lineage, 1),
            org_id=scope.org_id,
            project_id=scope.project_id,
            lineage=lineage,
            origin=origin,
            **content.model_dump(),
        )
        return await self.insert_once(scope, card)

    async def revise(self, scope: ProjectScope, base: Scorecard, content: CardContent) -> Scorecard | None:
        """Append a revision after `base`, only if `base` is still current. Racing appends contend for one key."""
        current = await self.current(scope, base.lineage)
        if current is None or current.id != base.id:
            return None
        version = base.version + 1
        revised = Scorecard(
            id=self.version_id(scope, base.lineage, version),
            org_id=scope.org_id,
            project_id=scope.project_id,
            lineage=base.lineage,
            version=version,
            origin=base.origin,
            **content.model_dump(),
        )
        try:
            return await self.insert(scope, revised)
        except DuplicateKeyError:
            return None
