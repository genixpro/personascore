# pyright: strict
"""Scorecard templates: the fixed criteria each kind of card asks, and writing a persona's card from one.

Criteria are fixed per template so that two sites, or two versions of one site, are judged on the same questions;
that is what makes their scores comparable. What changes per persona is who is asking: the grader reads each
question as that persona would. Until research exists for a persona, the weights and anchors are the template's
own; later the anchors are rewritten from what research found the persona cares about.
"""

from __future__ import annotations

import hashlib
import json

from personascore.general.backend.store import Store
from personascore.general.backend.store.personas import Persona
from personascore.general.backend.store.scorecards import (
    CalibrationRecord,
    CardContent,
    Criterion,
    ScorecardAuthoringSource,
    ScorecardRevision,
)
from personascore.ontology.backend.enums import CardOrigin, CardTemplate, ScorecardSourceKind
from personascore.ontology.backend.scope import ProjectScope
from personascore.scorecards.backend.calibration import META_SCORECARD, POLICY_VERSION
from personascore.scorecards.backend.rubrics import FIRST_IMPRESSION

# What each template is called in the library and the wizard.
NAMES: dict[CardTemplate, str] = {CardTemplate.first_impression: "First impression"}

# What the persona is doing when they see the page, told to the grader with the card.
VISITS: dict[CardTemplate, str] = {
    CardTemplate.first_impression: (
        "A first visit to this page, about two minutes, deciding whether the product is worth a closer look."
    ),
}


_TEMPLATES: dict[CardTemplate, list[Criterion]] = {CardTemplate.first_impression: FIRST_IMPRESSION}


def matches_original_template(card: ScorecardRevision) -> bool:
    """Recognize the exact released policy-1 First impression criteria, including every anchor and weight."""
    if card.template != CardTemplate.first_impression:
        return False
    payload = json.dumps([c.model_dump(mode="json") for c in card.criteria], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest() == "aa2aa9f6acc0cc66e5a2b82cf60b1d6a965ae3e73b49254683159159ba9d1283"


def template_criteria(template: CardTemplate) -> list[Criterion]:
    """The template's criteria, as fresh copies a card may keep or a user may later edit."""
    return [c.model_copy(deep=True) for c in _TEMPLATES[template]]


def template_calibration() -> CalibrationRecord:
    """Record the review policy for fixed, release-checked templates."""
    return CalibrationRecord(policy=POLICY_VERSION, rubric_version=META_SCORECARD.revision_number, outcome="passed")


async def ensure_card(store: Store, scope: ProjectScope, persona: Persona, template: CardTemplate) -> ScorecardRevision:
    """The persona's own card for this template, written from the template the first time it is needed.

    Kept once written, so every later run grades the persona against the same card and its scores stay comparable.
    Opening the editor and grading share the same scorecard_id, so they find the same card.
    """
    scorecard_id = store.scorecards.template_scorecard_id(scope, persona.id, template)
    existing = await store.scorecards.current(scope, scorecard_id)
    if existing is not None:
        return existing
    content = CardContent(
        name=NAMES[template],
        authoring_source=ScorecardAuthoringSource(kind=ScorecardSourceKind.personas, persona_ids=[persona.id]),
        template=template,
        criteria=template_criteria(template),
        calibration=template_calibration(),
    )
    card = await store.scorecards.create_scorecard(scope, scorecard_id, content, CardOrigin.template)
    await store.events.append(scope.project_id, ["scorecards"])
    return card
