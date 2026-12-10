# pyright: strict
"""Resolve persona inputs through their project scope or the approved directory."""

from collections.abc import Iterable
from dataclasses import dataclass

from personascore.general.backend.store import Store
from personascore.general.backend.store.committees import Committee
from personascore.general.backend.store.directory import SharedPersonaSnapshot
from personascore.general.backend.store.personas import Persona
from personascore.ontology.backend.persona_reference import PersonaReference, ProjectPersonaRef, SharedPersonaRef
from personascore.ontology.backend.scope import ProjectScope


@dataclass(frozen=True)
class PersonaRoster:
    """One consistent view of local personas and the requested shared profiles."""

    local: dict[str, Persona]
    shared: dict[str, SharedPersonaSnapshot]

    @classmethod
    async def read(cls, store: Store, scope: ProjectScope, refs: Iterable[PersonaReference]) -> "PersonaRoster":
        """Batch shared lookups without reading unrelated publications or private profiles."""
        ids = {ref.listing_id for ref in refs if isinstance(ref, SharedPersonaRef)}
        return cls({p.id: p for p in await store.personas.list(scope)}, await store.directory.approved(ids))

    def resolve(self, ref: PersonaReference) -> Persona | SharedPersonaSnapshot | None:
        """A withdrawn listing and an out-of-scope persona are unavailable."""
        return self.local.get(ref.persona_id) if isinstance(ref, ProjectPersonaRef) else self.shared.get(ref.listing_id)


def committee_refs(committees: Iterable[Committee]) -> list[PersonaReference]:
    """The references needed to render or resolve the supplied committees."""
    return [member.ref for committee in committees for member in committee.members]
