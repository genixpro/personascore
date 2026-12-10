# pyright: strict
"""Reviewed launch profiles. Each editorial finding is a paraphrase of the linked BLS duties section."""

from base64 import b64encode
from datetime import UTC, datetime
from pathlib import Path

from personascore.general.backend.store import Store
from personascore.general.backend.store.directory import SharedPersonaSnapshot
from personascore.ontology.backend.character import PersonaCharacter
from personascore.ontology.backend.enums import BuyingRole, ClaimKind, EvidenceKind
from personascore.ontology.backend.evidence import Claim, Source


def profile(
    name: str,
    segment: str,
    role: BuyingRole,
    *,
    first_name: str,
    summary: str,
    finding: str,
    kind: ClaimKind,
    page: str,
    title: str,
) -> SharedPersonaSnapshot:
    """Keep buying context separate from sourced occupational duties and date the editorial review."""
    source = Source(
        id="src_bls", url=f"https://www.bls.gov/ooh/{page}.htm", domain="bls.gov", title=title, kind=EvidenceKind.official
    )
    portrait = Path(__file__).with_name("portraits") / f"{first_name.lower()}.webp"
    character = PersonaCharacter(
        first_name=first_name, portrait="data:image/webp;base64," + b64encode(portrait.read_bytes()).decode("ascii")
    )
    return SharedPersonaSnapshot(
        character=character,
        name=name,
        segment=segment,
        buying_role=role,
        description=summary,
        snapshot_version="",
        publisher="Persona Score",
        origin="editorial",
        researched_at=datetime(2026, 12, 8, tzinfo=UTC),
        model="Editorial research",
        role_summary=summary,
        role_source_ids=[source.id],
        claims=[Claim(id="claim_1", kind=kind, statement=finding, source_ids=[source.id])],
        sources=[source],
    ).versioned()


async def seed_directory(store: Store) -> None:
    """Install the reviewed launch edition once. Moderator withdrawal survives all subsequent startups."""
    profiles = [
        profile(
            "Purchasing agent",
            "US organizational procurement",
            BuyingRole.gatekeeper,
            first_name="Mara",
            summary="Compares suppliers and negotiates the terms of an organization's purchases.",
            finding="A supplier's failure to meet contract terms prompts a review of what needs to change.",
            kind=ClaimKind.trigger,
            page="business-and-financial/purchasing-managers-buyers-and-purchasing-agents",
            title="Purchasing Managers, Buyers, and Purchasing Agents",
        ),
        profile(
            "Computer systems analyst",
            "US organizations evaluating IT changes",
            BuyingRole.evaluator,
            first_name="Jules",
            summary="Studies how the organization's systems work and assesses potential upgrades.",
            finding="Before recommending an installation, the analyst weighs its expected benefits against its cost.",
            kind=ClaimKind.objection,
            page="computer-and-information-technology/computer-systems-analysts",
            title="Computer Systems Analysts",
        ),
        profile(
            "Training and development manager",
            "US employee learning and development",
            BuyingRole.budget_owner,
            first_name="Robin",
            summary="Plans workforce training and aligns spending with learning priorities.",
            finding="A new training need prompts a review of learning materials against program goals.",
            kind=ClaimKind.trigger,
            page="management/training-and-development-managers",
            title="Training and Development Managers",
        ),
    ]
    for p in profiles:
        await store.directory.install_reviewed(p.name, p)
