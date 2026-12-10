# pyright: strict
"""Typed ids: one string type per kind of record, so a field that refers to a project cannot hold a persona's id.

Every id is its kind's prefix, an underscore and a suffix: `new_id` mints a 16-hex-digit suffix, and a few ids are
readable (`proj_sample`, test fixtures), so the suffix may be any letters, digits, underscores or dashes. Only the
prefix is what tells kinds apart, and that is what these types check. The pattern also reaches the JSON schema, so
the API documents which kind of id each field holds.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from pydantic import StringConstraints


def id_pattern(prefix: str) -> StringConstraints:
    """The constraint every id of one kind meets: the kind's prefix, an underscore, then the suffix.

    Public so a stored model can add it to its own `id` field (`Annotated[StoredId, id_pattern("proj")]`), which
    must keep `StoredId`'s `_id` alias and so cannot simply be retyped as `ProjectId`.
    """
    return StringConstraints(pattern=rf"^{prefix}_[A-Za-z0-9_-]+$")


WorkspaceId = Annotated[str, id_pattern("workspace")]
"""A workspace's id, e.g. `workspace_3f9a0c1b2d4e5f60`."""
ProjectId = Annotated[str, id_pattern("proj")]
"""A project's id."""
JobId = Annotated[str, id_pattern("job")]
"""The id of one piece of long-running work (a research run, a capture, a scoring run)."""
PersonaId = Annotated[str, id_pattern("per")]
"""A persona's id."""
CommitteeId = Annotated[str, id_pattern("com")]
"""A saved committee's id: a named group of a project's personas who represent a buying group."""
SourceId = Annotated[str, id_pattern("src")]
"""The id of one source a claim can cite: a web page the model provider read, or a note the user pasted."""

ClaimId = Annotated[str, id_pattern("claim")]
"""The id of one researched claim about a persona, unique within its research."""

ResearchId = Annotated[str, id_pattern("res")]
"""The id of one piece of research about a persona: what one research run found."""
AnalysisId = Annotated[str, id_pattern("pan")]
"""The id of one reading of a product's website: the description it proposed."""
SuggestionsId = Annotated[str, id_pattern("sug")]
"""The id of one set of suggested personas."""
ScorecardRevisionId = Annotated[str, id_pattern("card")]
"""The id of one scorecard revision: the questions, weights and anchors a page was or will be judged by."""
ScorecardDraftId = Annotated[str, id_pattern("scd")]
"""The id of one set of questions the model proposed for a scorecard a founder described."""
ScorecardId = Annotated[str, id_pattern("scl")]
"""The id every revision of one scorecard shares, so its history reads as one thing that changed over time."""
ScoringEvidenceId = Annotated[str, id_pattern("evd")]
"""The id of one capture: a page as a visitor would scroll it, at one screen size."""
EvaluationId = Annotated[str, id_pattern("eval")]
"""The id of one evaluation: one scorecard graded against one capture."""
ScoreRunId = Annotated[str, id_pattern("run")]
"""The id of one scoring run: a site's evaluation by one or more saved scorecards."""
ContentFormatId = Annotated[str, id_pattern("fmt")]
"""The id of one saved content format: the fields a piece of content is made of."""
ContentOptimizationId = Annotated[str, id_pattern("opt")]
"""The id of one optimization: rounds of candidates written to a format and judged with scorecards."""
CandidateId = Annotated[str, id_pattern("cand")]
"""The id of one candidate: one piece of content written or given in an optimization."""


def new_id(prefix: str) -> str:
    """A fresh random id such as `proj_1a2b3c4d5e6f7a8b`: the kind's prefix, then 16 hex characters (64 bits).

    The prefix makes an id readable in logs and URLs; 64 random bits make collisions negligible without a round
    trip to the database.
    """
    return f"{prefix}_{uuid.uuid4().hex[:16]}"
