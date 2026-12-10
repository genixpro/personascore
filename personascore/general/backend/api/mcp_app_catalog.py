# pyright: strict
"""Protocol descriptors for agent tasks served by the app's existing authorized routes."""

import re
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, create_model

from personascore.general.backend.api.mcp_catalog import Inputs, Operation, Success
from personascore.general.backend.api.schemas import JobOut
from personascore.general.backend.billing.judge_routes import JudgeLibrary
from personascore.general.backend.billing.routes import CheckoutOut, PackRequest, QuoteOut, WalletOut
from personascore.general.backend.store.api_keys import KeyInfo
from personascore.general.backend.store.formats import ContentFormatDefinition
from personascore.general.backend.store.loops import ImprovementDecision, ImprovementLoopCreate
from personascore.general.backend.store.optimizations import MAX_SCORECARDS
from personascore.general.backend.tenancy.agent_oauth import AgentInventory
from personascore.general.backend.tenancy.api_keys import AgentKeyCreate, KeyDeliveryOut
from personascore.ontology.backend.enums import OptimizationSize
from personascore.ontology.backend.ids import PersonaId, ScorecardId
from personascore.ontology.backend.sids import ScorecardRevisionSid
from personascore.optimizer.backend.runs import ContentOptimizationRequest
from personascore.optimizer.backend.schemas import (
    ContentFormatCheckOut,
    ContentFormatOut,
    ContentFormatTemplateOut,
    ContentOptimizationDetailOut,
    ContentOptimizationOut,
    ContentOptimizationQuoteOut,
    ContentOptimizationQuoteRequest,
)
from personascore.personas.backend.directory import (
    DirectoryDetail,
    DirectoryPage,
    ReviewItem,
    ReviewRequest,
    ShareRequest,
    SharingState,
)
from personascore.personas.backend.schemas import CommitteeCreate, CommitteeEdit, CommitteeOut, NewPersona, PersonaOut
from personascore.scorecards.backend.drafts import DraftRequest
from personascore.scorecards.backend.loop_routes import ImprovementLoopOut
from personascore.scorecards.backend.schemas import (
    ArchiveChange,
    CardCreate,
    CardDetail,
    CardEdit,
    CardListing,
    DraftOut,
    ScoreRunOut,
    TemplateOut,
)
from personascore.workspace.backend.team import InviteAddress, RoleChange, TeamInvitation, TeamView, WorkspaceName

_P = "/api/projects/{project_id}"
_O = "/api/workspaces/{workspace_id}"
_COMMITTEES = _P + "/committees"
_CARD = _P + "/scorecards"
_PERSONA = _P + "/personas/{persona_id}"
_SHARING = _PERSONA + "/sharing"
_DIRECTORY = "/api/persona-directory"
_TEAM = _O + "/team"
_FORMATS = _P + "/content-formats"
_OPTIMIZATIONS = _P + "/content-optimizations"

_IDS = {
    "workspace_slug": "Workspace slug from get_connection.",
    "project_id": "Project slug from get_connection or list_projects.",
    "persona_id": "Persona ID from list_personas or get_persona.",
    "committee_id": "Committee ID returned by list_committees.",
    "card_id": "Scorecard ID from list_scorecards or a revision ID from list_runnable_scorecard_revisions.",
    "scorecard_id": "Stable scorecard ID from list_scorecards.",
    "scorecard_revision_id": "Pinned revision from list_runnable_scorecard_revisions or a score run.",
    "job_id": "Job ID returned by start_scorecard_draft.",
    "draft_id": "Completed scorecard draft ID returned by get_scorecard_draft_for_job.",
    "loop_id": "Improvement loop ID from list_improvement_loops.",
    "format_id": "Saved format ID from list_content_formats.",
    "optimization_id": "ContentOptimization ID from start_content_optimization or list_content_optimizations.",
    "key": "Directory listing ID or share link ID from Persona Score.",
    "user_id": "Member ID from get_workspace_team.",
    "token": "Invitation code returned by get_workspace_team.",
    "key_id": "Credential ID returned by list_api_keys.",
    "connection": "Connection ID returned by list_agent_connections.",
}

_OPT_TERMS: dict[str, JsonValue] = {
    "project_id": "acme-onboarding",
    "scorecard_revision_ids": ["scorecard:first-impression@2"],
    "size": "quick",
}
_OPT_START: dict[str, JsonValue] = {
    **_OPT_TERMS,
    "name": "Homepage headline",
    "goal": "Explain the product value in one sentence",
    "request_id": "123e4567-e89b-42d3-a456-426614174000",
    "format": {"name": "Headline", "fields": [{"kind": "text", "label": "Headline"}]},
}


class Records[T](BaseModel):
    """A collection returned by an app operation."""

    value: list[T] = Field(description="Records returned by this operation.")


class AgentOptimizationQuote(ContentOptimizationQuoteRequest):
    """Price content generation and grading without starting a job."""

    model_config = ConfigDict(json_schema_extra={"examples": [_OPT_TERMS]})
    scorecard_revision_ids: list[ScorecardRevisionSid] = Field(
        min_length=1,
        max_length=MAX_SCORECARDS,
        description="Distinct revision IDs from list_runnable_scorecard_revisions.",
    )


class AgentOptimizationQuoteOut(ContentOptimizationQuoteOut):
    """ContentOptimization pricing and the terms required by the submission tool."""

    scorecard_revision_ids: list[ScorecardRevisionSid] = Field(description="Quoted revision IDs.")
    size: OptimizationSize = Field(description="Quoted optimization size.")
    has_starting: bool = Field(description="Whether the quoted work includes scoring the original version.")


class AgentOptimizationStart(ContentOptimizationRequest):
    """Start paid optimization and optionally apply a previously obtained estimate."""

    model_config = ConfigDict(json_schema_extra={"examples": [_OPT_START]})
    request_id: str = Field(
        pattern=r"^[A-Za-z0-9_-]{1,64}$",
        description="Generate a new UUID for a new optimization. Reuse it if you retry this operation.",
    )
    quote_id: str | None = Field(
        None,
        min_length=1,
        max_length=64,
        description="Optional price from quote_content_optimization. Omit to price and start in one call.",
    )
    scorecard_revision_ids: list[ScorecardRevisionSid] = Field(
        min_length=1,
        max_length=MAX_SCORECARDS,
        description="Current published revision IDs from list_runnable_scorecard_revisions.",
    )


class QuoteNewPersona(BaseModel):
    """Price research for a persona that the agent will create in the same operation."""

    request_id: UUID = Field(description="New UUID used both here and in create_researched_persona.")


class CreateResearchedPersona(NewPersona):
    """Create a persona and start paid research with an optional prior estimate."""

    request_id: UUID = Field(description="Generate a UUID for this persona. Reuse it on retries and with any prior quote.")
    quote_id: str | None = Field(
        None,
        min_length=1,
        description="Optional price from quote_new_persona_research for the same request UUID.",
    )


def action(
    name: str,
    title: str,
    description: str,
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"],
    path: str,
    *,
    output: type[BaseModel] = Success,
    body: type[BaseModel] | None = None,
    params: dict[str, Any] | None = None,
    destructive: bool = False,
    open_world: bool = False,
    resolve_scorecards: bool = False,
    quote_action: Literal["research"] | None = None,
    echoed_fields: frozenset[str] = frozenset(),
    read_only: bool = False,
) -> Operation:
    """Expose a specific app action without turning the route table into an executable tool."""
    fields: dict[str, Any] = {
        public_key: (str, Field(description=_IDS[public_key]))
        for key in re.findall(r"{(\w+)}", path)
        if (public_key := "workspace_slug" if key == "workspace_id" else key) in _IDS
    }
    if "key" in fields:
        fields["key"] = (str, Field(pattern=r"^(?:listing|link)_[A-Za-z0-9_-]+$", description=_IDS["key"]))
    if params:
        fields.update(params)
    inputs = create_model(name + "_input", __base__=(body, Inputs) if body else Inputs, **fields)
    return Operation(
        name,
        title,
        description,
        inputs,
        method,
        path,
        output,
        frozenset(body.model_fields) if body else frozenset(),
        destructive=destructive,
        open_world=open_world,
        uses_app_route=True,
        resolve_scorecards=resolve_scorecards,
        quote_action=quote_action,
        echoed_fields=echoed_fields,
        read_only=read_only,
    )


def app_operations() -> tuple[Operation, ...]:
    """Register project, directory and administrative workflows beyond the public REST API."""
    return (
        action(
            "list_committees",
            "List buying committees",
            "Find the project's committees and members.",
            "GET",
            _COMMITTEES,
            output=Records[CommitteeOut],
        ),
        action(
            "get_committee",
            "Read buying committee",
            "Read a committee and its member authoring weights.",
            "GET",
            _COMMITTEES + "/{committee_id}",
            output=CommitteeOut,
        ),
        action(
            "create_committee",
            "Create buying committee",
            "Save a named panel of project or shared personas.",
            "POST",
            _COMMITTEES,
            output=CommitteeOut,
            body=CommitteeCreate,
        ),
        action(
            "update_committee",
            "Update buying committee",
            "Change a committee name or its members and weights.",
            "PATCH",
            _COMMITTEES + "/{committee_id}",
            output=CommitteeOut,
            body=CommitteeEdit,
            destructive=True,
        ),
        action(
            "delete_committee",
            "Delete buying committee",
            "Remove a committee from the project.",
            "DELETE",
            _COMMITTEES + "/{committee_id}",
            destructive=True,
        ),
        action(
            "quote_new_persona_research",
            "Quote research for a new persona",
            "Price research on a persona that does not yet exist. Use the same request ID to create it.",
            "POST",
            _P + "/billing/quote",
            output=QuoteOut,
            body=QuoteNewPersona,
            quote_action="research",
        ),
        action(
            "create_researched_persona",
            "Create and research a persona",
            "Create a persona and start paid research for the chosen sections. Poll research_job.id, "
            "then read get_persona. Requires write and run.",
            "POST",
            _P + "/personas/wizard",
            output=PersonaOut,
            body=CreateResearchedPersona,
            destructive=True,
            open_world=True,
        ),
        action(
            "generate_persona_character",
            "Generate persona character",
            "Generate a fictional persona name and portrait or retry a failed generation. "
            "Poll get_job, then read get_persona.",
            "POST",
            _PERSONA + "/character",
            output=JobOut,
        ),
        action(
            "get_persona_sharing",
            "Preview persona sharing",
            "Read the preview and its version before sharing.",
            "GET",
            _SHARING,
            output=SharingState,
        ),
        action(
            "share_persona",
            "Share persona",
            "Publish an unlisted link or submit this exact preview for directory review.",
            "POST",
            _SHARING + "/{action}",
            output=SharingState,
            body=ShareRequest,
            params={
                "action": (Literal["link", "submit"], Field(description="Publish a link or submit the preview for review."))
            },
            open_world=True,
        ),
        action(
            "revoke_persona_link",
            "Revoke persona link",
            "Stop access through the persona's unlisted link.",
            "DELETE",
            _SHARING + "/link",
            destructive=True,
        ),
        action(
            "list_directory_personas",
            "List directory personas",
            "Find approved shared personas in Persona Score.",
            "GET",
            _DIRECTORY,
            output=DirectoryPage,
        ),
        action(
            "get_directory_persona",
            "Read directory persona",
            "Read the persona and evidence shared in the directory.",
            "GET",
            _DIRECTORY + "/{key}",
            output=DirectoryDetail,
        ),
        action(
            "import_directory_persona",
            "Import directory persona",
            "Copy a specific directory version into the project.",
            "POST",
            _P + "/personas/import/{key}",
            output=PersonaOut,
            params={
                "snapshot_version": (str, Field(description="Snapshot version read from get_directory_persona.")),
                "request_id": (str, Field(description="Fresh UUID for this import. Reuse it on retry.")),
            },
        ),
        action(
            "list_directory_reviews",
            "List directory reviews",
            "Find submissions awaiting an authorized directory reviewer.",
            "GET",
            _DIRECTORY + "/review",
            output=Records[ReviewItem],
        ),
        action(
            "review_directory_persona",
            "Review directory persona",
            "Record a decision on this submitted version.",
            "POST",
            _DIRECTORY + "/review/{key}",
            output=Success,
            body=ReviewRequest,
            destructive=True,
        ),
        action(
            "list_project_judges",
            "List scoring Judges",
            "Read saved Judges, model settings and the per-card price.",
            "GET",
            _P + "/judges",
            output=JudgeLibrary,
        ),
        action(
            "list_scorecards",
            "List project scorecards",
            "Inspect current scorecards and their latest results.",
            "GET",
            _CARD,
            output=Records[CardListing],
            params={"persona": (PersonaId | None, Field(None, description="Persona ID from list_personas."))},
        ),
        action(
            "list_scorecard_templates",
            "List scorecard templates",
            "Find available starting criteria and template IDs.",
            "GET",
            _CARD + "/templates",
            output=Records[TemplateOut],
        ),
        action(
            "create_scorecard",
            "Create scorecard",
            "Create a scorecard from a template or a completed calibrated draft. For a draft, reuse its request ID, "
            "name, description, and source.",
            "POST",
            _CARD,
            output=CardDetail,
            body=CardCreate,
        ),
        action(
            "start_scorecard_draft",
            "Draft scorecard criteria",
            "Draft and calibrate criteria for a brief, optionally informed by personas or a committee. "
            "Poll get_job, then use get_scorecard_draft.",
            "POST",
            _CARD + "/drafts",
            output=JobOut,
            body=DraftRequest,
        ),
        action(
            "get_scorecard_draft",
            "Read scorecard draft",
            "Read the proposed criteria after the draft job completes.",
            "GET",
            _CARD + "/drafts/{draft_id}",
            output=DraftOut,
        ),
        action(
            "get_scorecard_draft_for_job",
            "Find the draft produced by a scorecard job",
            "Get the completed draft ID and criteria, or check if the job is still in progress.",
            "GET",
            _CARD + "/drafts/by-job/{job_id}",
            output=DraftOut,
        ),
        action(
            "list_scorecard_runs",
            "List runs for a scorecard",
            "Find prior runs for this scorecard or its previous revisions.",
            "GET",
            _P + "/score-runs",
            output=Records[ScoreRunOut],
            params={"scorecard_id": (ScorecardId, Field(description=_IDS["scorecard_id"]))},
        ),
        action(
            "get_scorecard",
            "Read scorecard",
            "Read the current revision and library metadata for a scorecard.",
            "GET",
            _CARD + "/{scorecard_id}",
            output=CardDetail,
        ),
        action(
            "get_scorecard_revision",
            "Read a pinned scorecard revision",
            "Read the immutable criteria, weights, and anchors used by a score run.",
            "GET",
            _CARD + "/{scorecard_id}/revisions/{scorecard_revision_id}",
            output=CardDetail,
        ),
        action(
            "generate_scorecard_avatar",
            "Generate scorecard avatar",
            "Generate a missing scorecard icon or retry a failed icon generation. Poll get_job, then read get_scorecard.",
            "POST",
            _CARD + "/{card_id}/avatar",
            output=JobOut,
        ),
        action(
            "publish_scorecard_revision",
            "Publish scorecard revision",
            "Create a revision by providing a new name or a completed draft job for the current revision.",
            "POST",
            _CARD + "/{scorecard_id}/revisions",
            output=CardDetail,
            body=CardEdit,
            destructive=True,
        ),
        action(
            "set_scorecard_archived",
            "Archive or restore scorecard",
            "Set whether a scorecard is available for future runs.",
            "POST",
            _CARD + "/{scorecard_id}/archive",
            output=CardDetail,
            body=ArchiveChange,
            destructive=True,
        ),
        action(
            "list_improvement_loops",
            "List improvement loops",
            "Read the project's planned improvements and decisions.",
            "GET",
            _P + "/improvement-loops",
            output=Records[ImprovementLoopOut],
        ),
        action(
            "create_improvement_loop",
            "Create improvement loop",
            "Record an improvement goal using a completed single-scorecard run as the baseline.",
            "POST",
            _P + "/improvement-loops",
            output=ImprovementLoopOut,
            body=ImprovementLoopCreate,
        ),
        action(
            "record_improvement_decision",
            "Decide improvement loop",
            "Record a final decision using a later run of the same page, scorecard revision, and grading settings.",
            "POST",
            _P + "/improvement-loops/{loop_id}/decision",
            output=ImprovementLoopOut,
            body=ImprovementDecision,
            destructive=True,
        ),
        action(
            "list_content_format_templates",
            "List content format templates",
            "Find ready-made schemas for types of copy.",
            "GET",
            _FORMATS + "/templates",
            output=Records[ContentFormatTemplateOut],
        ),
        action(
            "check_content_format",
            "Check content format",
            "Validate the format and get the generated keys for its fields.",
            "POST",
            _FORMATS + "/check",
            output=ContentFormatCheckOut,
            body=ContentFormatDefinition,
            read_only=True,
        ),
        action(
            "list_content_formats",
            "List saved formats",
            "Find reusable formats saved in the project.",
            "GET",
            _FORMATS,
            output=Records[ContentFormatOut],
        ),
        action(
            "save_content_format",
            "Save content format",
            "Save a reusable schema for generated copy.",
            "POST",
            _FORMATS,
            output=ContentFormatOut,
            body=ContentFormatDefinition,
        ),
        action(
            "replace_content_format",
            "Replace content format",
            "Replace a saved format. Existing optimizations keep their copy.",
            "PUT",
            _FORMATS + "/{format_id}",
            output=ContentFormatOut,
            body=ContentFormatDefinition,
            destructive=True,
        ),
        action(
            "delete_content_format",
            "Delete content format",
            "Remove a reusable format from the project.",
            "DELETE",
            _FORMATS + "/{format_id}",
            destructive=True,
        ),
        action(
            "quote_content_optimization",
            "Quote content optimization",
            "Estimate the cost without starting work. Match size, scorecards, and baseline presence when submitting.",
            "POST",
            _OPTIMIZATIONS + "/quote",
            output=AgentOptimizationQuoteOut,
            echoed_fields=frozenset({"scorecard_revision_ids", "size", "has_starting"}),
            body=AgentOptimizationQuote,
            resolve_scorecards=True,
        ),
        action(
            "start_content_optimization",
            "Optimize content",
            "Start paid content optimization. Poll get_job with job.id, then use get_content_optimization.",
            "POST",
            _OPTIMIZATIONS,
            output=ContentOptimizationOut,
            body=AgentOptimizationStart,
            destructive=True,
            resolve_scorecards=True,
        ),
        action(
            "list_content_optimizations",
            "List content optimizations",
            "Find optimization jobs and their outcomes.",
            "GET",
            _OPTIMIZATIONS,
            output=Records[ContentOptimizationOut],
        ),
        action(
            "get_content_optimization",
            "Read content optimization",
            "Read original content, generated candidates and their score evidence.",
            "GET",
            _OPTIMIZATIONS + "/{optimization_id}",
            output=ContentOptimizationDetailOut,
        ),
        action(
            "get_workspace_team",
            "Read workspace team",
            "Read members, roles and outstanding invitations.",
            "GET",
            _TEAM,
            output=TeamView,
        ),
        action(
            "rename_workspace",
            "Rename workspace",
            "Replace the workspace display name.",
            "PATCH",
            _TEAM,
            output=Success,
            body=WorkspaceName,
            destructive=True,
        ),
        action(
            "set_workspace_member_role",
            "Change member role",
            "Set a member's role using their ID from get_workspace_team.",
            "PATCH",
            _TEAM + "/members/{user_id}",
            output=Success,
            body=RoleChange,
            destructive=True,
        ),
        action(
            "remove_workspace_member",
            "Remove member",
            "Remove a member or leave the workspace using the corresponding member ID.",
            "DELETE",
            _TEAM + "/members/{user_id}",
            destructive=True,
        ),
        action(
            "invite_workspace_member",
            "Invite workspace member",
            "Send an invitation to the specified email address.",
            "POST",
            _TEAM + "/invitations",
            output=TeamInvitation,
            body=InviteAddress,
            destructive=True,
            open_world=True,
        ),
        action(
            "revoke_workspace_invitation",
            "Revoke workspace invitation",
            "Revoke an outstanding invitation.",
            "DELETE",
            _TEAM + "/invitations/{token}",
            destructive=True,
        ),
        action(
            "get_workspace_billing",
            "Read workspace billing",
            "Read balance, credit packs, and recent transactions.",
            "GET",
            _O + "/billing",
            output=WalletOut,
            params={
                "before": (
                    int | None,
                    Field(None, description="Sequence number of the last history row on the previous page."),
                ),
                "purchase": (str | None, Field(None, description="Purchase ID from the billing return URL after checkout.")),
            },
        ),
        action(
            "start_checkout",
            "Start credit checkout",
            "Open checkout for a credit pack. Return the link for the user to complete payment.",
            "POST",
            _O + "/billing/checkout",
            output=CheckoutOut,
            body=PackRequest,
            open_world=True,
        ),
        action(
            "prepare_api_key",
            "Prepare API key issuance",
            "Prepare a scoped key and return a receipt for the connected client's private credential exchange.",
            "POST",
            _O + "/api-keys/deliveries",
            output=KeyDeliveryOut,
            body=AgentKeyCreate,
        ),
        action(
            "prepare_api_key_rotation",
            "Prepare API key rotation",
            "Prepare a replacement key with the same permissions. Redeem the receipt privately before revoking the old key.",
            "POST",
            _O + "/api-keys/{key_id}/rotation-deliveries",
            output=KeyDeliveryOut,
        ),
        action(
            "list_api_keys",
            "List workspace API keys",
            "Read key metadata and expiry dates.",
            "GET",
            _O + "/api-keys",
            output=Records[KeyInfo],
        ),
        action(
            "revoke_api_key",
            "Revoke workspace API key",
            "Immediately end a key's access.",
            "DELETE",
            _O + "/api-keys/{key_id}",
            destructive=True,
        ),
        action(
            "list_agent_connections",
            "List agent connections",
            "Read delegated connections, scopes, and status.",
            "GET",
            _O + "/agent-connections",
            output=AgentInventory,
        ),
        action(
            "revoke_agent_connection",
            "Revoke agent connection",
            "End the connection and its delegated credentials.",
            "DELETE",
            _O + "/agent-connections/{connection}",
            destructive=True,
        ),
    )
