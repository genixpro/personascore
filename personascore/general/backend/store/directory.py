# pyright: strict
"""Publication records. Each channel holds an independent frozen copy of the explicitly shared fields."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import datetime
from hashlib import sha256
from secrets import token_urlsafe
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator
from pymongo import ReturnDocument

from personascore.general.backend.store.mongo import Db, Doc
from personascore.ontology.backend.character import PersonaCharacter
from personascore.ontology.backend.demographics import DemographicObservation
from personascore.ontology.backend.enums import BuyingRole
from personascore.ontology.backend.evidence import Claim, Source
from personascore.ontology.backend.ids import SourceId, new_id
from personascore.ontology.backend.measures import ResearchConfidence
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.sections import Sections, default_sections
from personascore.ontology.backend.stored import StoredModel


class SharedProfile(BaseModel):
    """Fields recipients may see and import. Publication never serializes a tenant document."""

    character: PersonaCharacter | None = Field(default=None, description="Generated fictional identity, once ready.")
    name: str = Field(description="Persona title.")
    segment: str = Field(description="Audience segment.")
    buying_role: BuyingRole = Field(description="Role in the purchase.")
    description: str = Field(description="Confirmed public description.")
    version: str = Field(description="Immutable snapshot version.")
    publisher: str = Field(description="Confirmed publisher display name.")
    origin: Literal["community", "editorial"] = Field(description="Who curated the entry.")
    researched_at: datetime | None = Field(description="Original evidence date.")
    model: str = Field(description="Research method or model.")
    role_summary: str = Field(description="Cited role summary.")
    role_confidence: ResearchConfidence | None = Field(
        description="Model assessment of the evidence supporting the role summary.",
        default=None,
        exclude_if=lambda value: value is None,
    )
    role_source_ids: list[SourceId] = Field(description="Sources supporting the summary.")
    claims: list[Claim] = Field(description="Only findings with citations.")
    demographics: list[DemographicObservation] | None = Field(
        default=None, description="Structured demographic observations. Null on legacy research."
    )
    sources: list[Source] = Field(description="Only referenced sources, with excerpts removed.")
    sections: Sections = Field(
        default_factory=default_sections, description="The sections the persona chose and its research covered."
    )

    @model_validator(mode="after")
    def _shareable_evidence(self) -> Self:
        """Every statement is supported and no unused source or excerpt leaves the source project."""
        if (self.role_summary and not self.role_source_ids) or any(not claim.source_ids for claim in self.claims):
            raise ValueError("shared statements require citations")
        cited = set(self.role_source_ids).union(*(claim.source_ids for claim in self.claims))
        cited.update({sid for item in self.demographics or () for sid in item.citations()})
        sources = {source.id for source in self.sources}
        if cited != sources or len(sources) != len(self.sources) or any(source.excerpts for source in self.sources):
            raise ValueError("shared sources must match the citations and omit excerpts")
        return self

    def versioned(self) -> Self:
        """Hash the confirmed public content so an update invalidates earlier previews.

        The default sections are left out of the hash, so a listing made before sections could be chosen keeps the
        version its previews and reviews already name.
        """
        exclude = {"version"} | ({"sections"} if self.sections == default_sections() else set[str]())
        if self.demographics is None:
            exclude.add("demographics")
        content = self.model_dump_json(exclude=exclude)
        return self.model_copy(update={"version": sha256(content.encode()).hexdigest()})


LINK_PREFIX = "link_"


def is_link_key(key: str) -> bool:
    """Whether a directory key is an unlisted link's token (a capability) rather than an approved listing's id."""
    return key.startswith(LINK_PREFIX)


class Publication(StoredModel):
    """One stable listing and its independently controlled versions."""

    origin_key: str = Field(description="Private grouping key, never returned to readers.")
    published: SharedProfile | None = Field(default=None, description="Last approved version.")
    pending: SharedProfile | None = Field(default=None, description="Version awaiting review.")
    linked: SharedProfile | None = Field(default=None, description="Unlisted snapshot.")
    token: str | None = Field(default=None, description="Revocable unlisted capability.")
    link_owner: str | None = Field(default=None, description="User who shared the link.")
    reason: str = Field(default="", description="Review feedback visible to the originating team.")


class DirectoryRepository:
    """Cross-tenant reads return only approved or capability-authorized snapshots."""

    def __init__(self, db: Db) -> None:
        self._coll = db["persona_directory"]

    async def ensure_indexes(self) -> None:
        """One stable listing per origin and indexed link resolution."""
        await self._coll.create_index("origin_key", unique=True)
        await self._coll.create_index("token")

    def _origin(self, scope: ProjectScope, persona_id: str) -> str:
        """A private key scoped to the source project."""
        return f"{scope.org_id}/{scope.project_id}/{persona_id}"

    async def own(self, scope: ProjectScope, persona_id: str) -> Publication | None:
        """Private status visible through the source project only."""
        found = await self._coll.find_one({"origin_key": self._origin(scope, persona_id)})
        return Publication.model_validate(found) if found else None

    async def _save(self, origin: str, fields: Mapping[str, object]) -> Publication:
        """Atomically change one channel without disturbing the others."""
        initial = Publication(id=new_id("listing"), origin_key=origin).to_mongo()
        for name in fields:
            initial.pop(name, None)
        found = await self._coll.find_one_and_update(
            {"origin_key": origin},
            {"$setOnInsert": initial, "$set": dict(fields)},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return Publication.model_validate(found)

    async def submit(self, scope: ProjectScope, persona_id: str, profile: SharedProfile) -> Publication:
        """Stage a frozen version for the reviewer while serving the last approval."""
        return await self._save(self._origin(scope, persona_id), {"pending": profile.model_dump(), "reason": ""})

    async def install_reviewed(self, name: str, profile: SharedProfile) -> None:
        """Install an editorial listing once and fill missing artwork on still-published editions."""
        if profile.origin != "editorial" or not profile.claims or any(not c.source_ids for c in profile.claims):
            raise ValueError("editorial publication requires sourced findings")
        key = f"editorial/{name}"
        initial = Publication(id=new_id("listing"), origin_key=key, pending=profile)
        await self._coll.update_one({"origin_key": key}, {"$setOnInsert": initial.to_mongo()}, upsert=True)

        # Promote through the same compare-and-set as a reviewer. A withdrawal has no pending version.
        record = await self._coll.find_one({"origin_key": key, "pending.version": profile.version}, {"_id": 1})
        if record:
            await self.decide(str(record["_id"]), profile.version, "approve", "")

        # Legacy editions can have different approved copy. Only enrich the version we actually read.
        missing = {"origin_key": key, "published.origin": "editorial", "published.character": None}
        if profile.character and (legacy := await self._coll.find_one(missing, {"published": 1})):
            approved = SharedProfile.model_validate(legacy["published"])
            enriched = approved.model_copy(update={"character": profile.character}).versioned()
            await self._coll.update_one(
                {**missing, "published.version": approved.version},
                {"$set": {"published.character": profile.character.model_dump(), "published.version": enriched.version}},
            )

    async def create_link(self, scope: ProjectScope, persona_id: str, profile: SharedProfile, uid: str) -> Publication:
        """Concurrent creates return the same frozen link until its creator or org owner revokes it."""
        record = await self._save(self._origin(scope, persona_id), {})
        token = LINK_PREFIX + token_urlsafe(32)
        found = await self._coll.find_one_and_update(
            {"_id": record.id},
            [
                {
                    "$set": {
                        "token": {"$ifNull": ["$token", token]},
                        "linked": {"$ifNull": ["$linked", {"$literal": profile.model_dump()}]},
                        "link_owner": {"$ifNull": ["$link_owner", {"$literal": uid}]},
                    }
                }
            ],
            return_document=ReturnDocument.AFTER,
        )
        return Publication.model_validate(found)

    async def revoke(self, scope: ProjectScope, persona_id: str, uid: str, *, owner: bool) -> bool:
        """Only the creator or an organization owner may remove a link."""
        query: Doc = {"origin_key": self._origin(scope, persona_id), "linked": {"$ne": None}}
        if not owner:
            query["link_owner"] = uid
        result = await self._coll.update_one(query, {"$set": {"linked": None, "token": None, "link_owner": None}})
        return result.matched_count == 1

    async def visible(self, key: str) -> SharedProfile | None:
        """Resolve precisely the channel addressed by this id."""
        field = "linked" if is_link_key(key) else "published"
        found = await self._coll.find_one({"token" if field == "linked" else "_id": key, field: {"$ne": None}}, {field: 1})
        return SharedProfile.model_validate(found[field]) if found else None

    async def approved(self, ids: Collection[str]) -> dict[str, SharedProfile]:
        """Read only current public versions; a private share link cannot resolve as a member."""
        if not ids:
            return {}
        rows = self._coll.find({"_id": {"$in": list(ids)}, "published": {"$ne": None}}, {"published": 1})
        return {str(row["_id"]): SharedProfile.model_validate(row["published"]) async for row in rows}

    async def listings(self, *, review: bool = False) -> list[Publication]:
        """Approved entries for readers, plus pending entries for authenticated reviewers."""
        query: Doc = {"published": {"$ne": None}}
        if review:
            query = {"$or": [query, {"pending": {"$ne": None}}]}
        return [Publication.model_validate(d) async for d in self._coll.find(query).sort("_id", 1)]

    async def decide(
        self, listing: str, version: str, decision: Literal["approve", "decline", "withdraw"], reason: str
    ) -> bool:
        """Compare the reviewed version before changing visibility; an approval promotes only that snapshot."""
        field = "published" if decision == "withdraw" else "pending"
        query = {"_id": listing, f"{field}.version": version}
        changes: Doc = {field: None, "reason": {"$literal": reason}}
        if decision == "approve":
            changes["published"] = "$pending"
        result = await self._coll.update_one(query, [{"$set": changes}])
        return result.matched_count == 1
