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
    CaptureId,
    ClaimId,
    EvaluationId,
    JobId,
    OrgId,
    PersonaId,
    ProjectId,
    ResearchId,
    ScorecardId,
    ScoreRunId,
    SourceId,
    new_id,
)
from personascore.ontology.backend.scope import OrgScope, ProjectScope
from personascore.ontology.backend.stored import StoredDocument, StoredId, StoredModel, now, validated_fields

__all__ = [
    "Backing",
    "BuyingRole",
    "CaptureId",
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
    "OrgId",
    "OrgScope",
    "PersonaId",
    "ProjectId",
    "ProjectScope",
    "ResearchId",
    "ScoreRunId",
    "ScorecardId",
    "Source",
    "SourceId",
    "StoredDocument",
    "StoredId",
    "StoredModel",
    "Viewport",
    "backing_of",
    "new_id",
    "now",
    "validated_fields",
]
