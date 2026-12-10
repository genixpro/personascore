# pyright: strict
"""The ontology: the ids, vocabularies and shared shapes every module builds on.

Re-exported here so callers write `from personascore.ontology.backend import ProjectScope, Claim, new_id`.
"""

from personascore.ontology.backend.enums import (
    Backing,
    BuyingRole,
    CaptureOutcome,
    CardTemplate,
    ClaimKind,
    EvidenceKind,
    JobKind,
    JobState,
    MemberRole,
    Viewport,
)
from personascore.ontology.backend.evidence import Claim, Source, backing_of
from personascore.ontology.backend.ids import (
    ClaimId,
    EvaluationId,
    JobId,
    PersonaId,
    ProjectId,
    ResearchId,
    ScorecardId,
    ScorecardRevisionId,
    ScoreRunId,
    ScoringEvidenceId,
    SourceId,
    WorkspaceId,
    new_id,
)
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.stored import StoredDocument, StoredId, StoredModel, now, validated_fields

__all__ = [
    "Backing",
    "BuyingRole",
    "CaptureOutcome",
    "CardTemplate",
    "Claim",
    "ClaimId",
    "ClaimKind",
    "EvaluationId",
    "EvidenceKind",
    "JobId",
    "JobKind",
    "JobState",
    "MemberRole",
    "PersonaId",
    "ProjectId",
    "ProjectScope",
    "ResearchId",
    "ScoreRunId",
    "ScorecardId",
    "ScorecardRevisionId",
    "ScoringEvidenceId",
    "Source",
    "SourceId",
    "StoredDocument",
    "StoredId",
    "StoredModel",
    "Viewport",
    "WorkspaceId",
    "WorkspaceScope",
    "backing_of",
    "new_id",
    "now",
    "validated_fields",
]
