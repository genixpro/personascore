# pyright: strict
"""Readable, typed names for logical records and immutable scorecard revisions."""

from __future__ import annotations

import re
import unicodedata
from enum import StrEnum
from typing import Annotated

from pydantic import StringConstraints


class SidKind(StrEnum):
    """Namespaces for project resources with independent identities."""

    workspace = "workspace"
    project = "project"
    persona = "persona"
    committee = "committee"
    scorecard = "scorecard"
    draft = "draft"
    improvement = "improvement"
    run = "run"
    evidence = "evidence"
    evaluation = "evaluation"
    job = "job"
    research = "research"
    analysis = "analysis"
    suggestions = "suggestions"


_RESERVED = {
    SidKind.workspace: {"new"},
    SidKind.project: {"new"},
    SidKind.persona: {"new", "committees", "suggestions", "wizard"},
    SidKind.committee: {"new"},
    SidKind.scorecard: {"new", "templates", "drafts"},
    SidKind.improvement: {"new"},
}
_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_MAX_SLUG = 64


ScorecardRevisionSid = Annotated[str, StringConstraints(pattern=r"^scorecard:[a-z0-9]+(?:-[a-z0-9]+)*@[1-9][0-9]{0,8}$")]
"""The published form of a pinned scorecard revision."""


def make_slug(kind: SidKind, label: str, attempt: int = 1) -> str:
    """Give one candidate in the namespace, shortening its label to fit the collision suffix."""
    latin = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode().lower()
    base = "-".join(re.findall(r"[a-z0-9]+", latin)) or kind.value
    if base in _RESERVED.get(kind, set()):
        base = f"{base}-{kind}"
    suffix = f"-{attempt}" if attempt > 1 else ""
    return base[: _MAX_SLUG - len(suffix)].rstrip("-") + suffix


def parse_sid(value: str, kind: SidKind) -> tuple[str, int | None] | None:
    """Read a typed SID or its route segment, rejecting anything outside that namespace."""
    token = value.removeprefix(f"{kind}:")
    slug, at, revision = token.partition("@")
    if len(slug) > _MAX_SLUG or not _SLUG.fullmatch(slug):
        return None
    if at:
        if kind != SidKind.scorecard or not re.fullmatch(r"[1-9][0-9]{0,8}", revision):
            return None
        return slug, int(revision)
    return slug, None


def sid(kind: SidKind, slug: str, revision: int | None = None) -> str:
    """Format the same stored name for an agent or public API client."""
    version = f"@{revision}" if revision is not None else ""
    return f"{kind}:{slug}{version}"
