"""Sample stored documents for tests: one valid instance of each project document, to override per test."""

from __future__ import annotations

from typing import Any

from personascore.conftest import ORG_ID, PROJECT_ID, USER_ID
from personascore.general.backend.store.captures import Capture
from personascore.general.backend.store.committees import Committee, CommitteeMember
from personascore.general.backend.store.evaluations import CriterionResult, Evaluation
from personascore.general.backend.store.formats import ContentFormat, FormatField
from personascore.general.backend.store.jobs import Job
from personascore.general.backend.store.optimizations import Candidate, Grading, Optimization, PinnedCard, QuestionNote
from personascore.general.backend.store.personas import Persona
from personascore.general.backend.store.research import PersonaResearch
from personascore.general.backend.store.score_runs import RunCard, ScoreRun
from personascore.general.backend.store.scorecard_avatars import ScorecardAvatar, ScorecardAvatarRepository
from personascore.general.backend.store.scorecards import Anchor, Criterion, Scorecard, ScorecardSource
from personascore.ontology.backend.enums import (
    CandidateOrigin,
    CaptureOutcome,
    CardOrigin,
    CardTemplate,
    ClaimKind,
    EvidenceKind,
    FieldKind,
    JobKind,
    OptimizationSize,
    ScorecardSourceKind,
    Viewport,
)
from personascore.ontology.backend.evidence import Claim, Source
from personascore.ontology.backend.scope import ProjectScope

SCOPE = ProjectScope(org_id=ORG_ID, project_id=PROJECT_ID)
"""The scope of the `project` fixture (conftest.py)."""

_TENANT: dict[str, Any] = {"org_id": ORG_ID, "project_id": PROJECT_ID}


def persona(persona_id: str = "per_1", /, **fields: Any) -> Persona:
    """A persona in the test project."""
    base: dict[str, Any] = {"name": "Head of Product", "segment": "B2B software, 20 to 80 people", "created_by": USER_ID}
    return Persona(id=persona_id, **(_TENANT | base | fields))


def committee(committee_id: str = "com_1", /, **fields: Any) -> Committee:
    """A two-member committee in the test project, weighting `per_1` above `per_2`."""
    members = [CommitteeMember(persona_id="per_1", weight=3), CommitteeMember(persona_id="per_2", weight=1)]
    base: dict[str, Any] = {"name": "Procurement", "members": members, "created_by": USER_ID}
    return Committee(id=committee_id, **(_TENANT | base | fields))


def job(job_id: str = "job_1", /, **fields: Any) -> Job:
    """A queued scoring job in the test project."""
    base: dict[str, Any] = {"kind": JobKind.score_run, "subject_id": "run_1", "created_by": USER_ID}
    return Job(id=job_id, **(_TENANT | base | fields))


def capture(capture_id: str = "cap_1", /, **fields: Any) -> Capture:
    """A successful three-frame desktop capture in the test project."""
    base: dict[str, Any] = {
        "url": "https://acme.example",
        "final_url": "https://acme.example/",
        "viewport": Viewport.desktop,
        "outcome": CaptureOutcome.ok,
        "pdf_path": f"orgs/{ORG_ID}/projects/{PROJECT_ID}/captures/{capture_id}/desktop.pdf",
        "text_path": f"orgs/{ORG_ID}/projects/{PROJECT_ID}/captures/{capture_id}/desktop.txt",
        "frames": 3,
    }
    return Capture(id=capture_id, **(_TENANT | base | fields))


def criterion(criterion_id: str = "proof", weight: float = 1, /, **fields: Any) -> Criterion:
    """A criterion with a low and a high anchor."""
    base: dict[str, Any] = {
        "weight": weight,
        "question": f"Is there {criterion_id}?",
        "anchors": [Anchor(score=0, text="None at all."), Anchor(score=100, text="Plenty, and specific.")],
    }
    return Criterion(id=criterion_id, **(base | fields))


def scorecard(card_id: str = "card_1", /, **fields: Any) -> Scorecard:
    """A two-criterion first-impression card that `per_1` judges with."""
    base: dict[str, Any] = {
        "lineage": "scl_1",
        "name": "First impression",
        "source": ScorecardSource(kind=ScorecardSourceKind.personas, persona_ids=["per_1"]),
        "origin": CardOrigin.template,
        "template": CardTemplate.first_impression,
        "criteria": [criterion("relevance", 3), criterion("proof", 1)],
    }
    return Scorecard(id=card_id, **(_TENANT | base | fields))


TINY_WEBP = "data:image/webp;base64,V0VCUA=="
"""A stand-in for stored artwork: the shape of a thumbnail address, with four bytes where the picture would be."""


def scorecard_avatar(*, scope: ProjectScope = SCOPE, lineage: str = "scl_1", **fields: Any) -> ScorecardAvatar:
    """The avatar of the sample scorecard: a door, under the id its lineage gives it. Pass `scope` for another project."""
    base: dict[str, Any] = {
        "org_id": scope.org_id,
        "project_id": scope.project_id,
        "lineage": lineage,
        "subject": "A door standing slightly open in its frame.",
        "image": TINY_WEBP,
        "job_id": "job_1",
        "model": "gemini-3.1-flash-image",
        "created_by": USER_ID,
    }
    return ScorecardAvatar(id=ScorecardAvatarRepository.avatar_id(scope, lineage), **(base | fields))


def criterion_result(criterion_id: str = "proof", score: float = 50, /, **fields: Any) -> CriterionResult:
    """One criterion's result with no spread between repeats."""
    base: dict[str, Any] = {
        "score": score,
        "question": f"Is there {criterion_id}?",
        "weight": 1,
        "low": score,
        "high": score,
        "page": 1,
        "evidence": "Customer logos under the first screen.",
        "improvement": "Name one customer's result.",
    }
    return CriterionResult(criterion_id=criterion_id, **(base | fields))


def evaluation(evaluation_id: str = "eval_1", /, **fields: Any) -> Evaluation:
    """A scored evaluation of `cap_1` against `card_1` in `run_1`."""
    base: dict[str, Any] = {
        "run_id": "run_1",
        "card_id": "card_1",
        "capture_id": "cap_1",
        "viewport": Viewport.desktop,
        "model": "test-model",
        "repeat_totals": [48.0, 52.0],
        "total": 50.0,
        "criteria": [criterion_result()],
    }
    return Evaluation(id=evaluation_id, **(_TENANT | base | fields))


def run_card(card_id: str, /, **fields: Any) -> RunCard:
    """A selected revision for a run fixture."""
    return RunCard(**({"card_id": card_id, "lineage": "scl_1", "name": "Pricing", "version": 1} | fields))


def score_run(run_id: str = "run_1", /, **fields: Any) -> ScoreRun:
    """A scoring run on one saved card, just asked for."""
    base: dict[str, Any] = {
        "job_id": "job_1",
        "url": "https://acme.example",
        "scorecard_ids": ["card_1"],
        "cards": [run_card("card_1")],
        "created_by": USER_ID,
    }
    return ScoreRun(id=run_id, **(_TENANT | base | fields))


def source(source_id: str = "src_1", /, **fields: Any) -> Source:
    """A forum thread the provider cited."""
    base: dict[str, Any] = {
        "url": f"https://www.reddit.com/r/ProductManagement/comments/{source_id}/",
        "domain": "reddit.com",
        "kind": EvidenceKind.practitioner_account,
    }
    return Source(id=source_id, **(base | fields))


def claim(claim_id: str = "claim_1", /, **fields: Any) -> Claim:
    """A pain tied to the sample source."""
    base: dict[str, Any] = {
        "kind": ClaimKind.pain,
        "statement": "Event tracking breaks without warning when the front end changes.",
        "source_ids": ["src_1"],
    }
    return Claim(id=claim_id, **(base | fields))


def research(research_id: str = "res_1", /, **fields: Any) -> PersonaResearch:
    """Research on the sample persona: one sourced pain and one hypothesis."""
    base: dict[str, Any] = {
        "persona_id": "per_1",
        "job_id": "job_1",
        "model": "gemini-3.8-flash",
        "role_summary": "Owns the roadmap and answers for adoption.",
        "claims": [claim(), claim("claim_2", kind=ClaimKind.objection, statement="Setup will eat a sprint.", source_ids=[])],
        "sources": [source()],
        "created_by": USER_ID,
    }
    return PersonaResearch(id=research_id, **(_TENANT | base | fields))


def text_field(key: str = "headline", /, **fields: Any) -> FormatField:
    """A one-line text field named after its key."""
    base: dict[str, Any] = {"key": key, "label": key.replace("_", " ").capitalize(), "kind": FieldKind.text}
    return FormatField(**(base | fields))


def content_format(format_id: str = "fmt_1", /, **fields: Any) -> ContentFormat:
    """A saved hero format in the test project: a headline of at most 60 characters and a subheadline."""
    base: dict[str, Any] = {
        "name": "Hero section",
        "description": "The first thing a visitor reads on the home page.",
        "fields": [text_field("headline", max_length=60), text_field("subheadline", max_length=140)],
        "created_by": USER_ID,
    }
    return ContentFormat(id=format_id, **(_TENANT | base | fields))


def optimization(optimization_id: str = "opt_1", /, **fields: Any) -> Optimization:
    """A quick optimization of the hero format, judged with `card_1`, just asked for."""
    base: dict[str, Any] = {
        "job_id": "job_1",
        "request_id": "req-1",
        "name": "Home page hero",
        "goal": "Make a head of product want to read on.",
        "format": content_format().model_dump(include={"name", "description", "fields"}),
        "cards": [PinnedCard(card_id="card_1", name="First impression")],
        "size": OptimizationSize.quick,
        "rounds": 2,
        "per_round": 2,
        "finalists": 2,
        "model": "test-model",
        "effort": "medium",
        "created_by": USER_ID,
    }
    return Optimization(id=optimization_id, **(_TENANT | base | fields))


def grading(total: float = 50, /, **fields: Any) -> Grading:
    """One grading with `card_1`, in a candidate's first check."""
    note = QuestionNote(
        criterion_id="proof",
        question="Is there proof?",
        score=round(total),
        noticed="Says what it does.",
        improvement="Name a result.",
    )
    base: dict[str, Any] = {
        "card_id": "card_1",
        "check": 1,
        "total": total,
        "questions": [note],
    }
    return Grading(**(base | fields))


def candidate(candidate_id: str = "cand_1", /, **fields: Any) -> Candidate:
    """A first-round candidate of `opt_1`, not yet judged."""
    base: dict[str, Any] = {
        "optimization_id": "opt_1",
        "round": 1,
        "origin": CandidateOrigin.fresh,
        "content": {"headline": "Dashboards your shop will read", "subheadline": "Set up in an afternoon."},
    }
    return Candidate(id=candidate_id, **(_TENANT | base | fields))
