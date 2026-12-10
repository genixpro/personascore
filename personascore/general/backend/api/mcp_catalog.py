# pyright: strict
"""Task-oriented MCP contracts backed by the app's public domain operations."""

from copy import deepcopy
from dataclasses import dataclass, field
from functools import cache
from typing import Any, Literal
from uuid import UUID

from mcp import types
from pydantic import BaseModel, ConfigDict, Field, JsonValue

from personascore.general.backend.api.public_contract import Page
from personascore.general.backend.api.public_references import describe_fields
from personascore.general.backend.api.schemas import JobOut
from personascore.general.backend.billing.routes import QuoteOut
from personascore.general.backend.store.api_keys import AgentGrant
from personascore.general.backend.store.score_runs import MAX_RUN_CARDS
from personascore.general.backend.store.wallet import Tier
from personascore.ontology.backend.sids import ScorecardRevisionSid
from personascore.personas.backend.public_schemas import PersonaDetailOut, PersonaOut
from personascore.personas.backend.schemas import PersonaCreate, PersonaSuggestionsOut
from personascore.scorecards.backend.public import ScorecardChoice
from personascore.scorecards.backend.schemas import ScorecardRunDetailOut, ScorecardRunOut
from personascore.sites.backend.document_intake import DocumentHandoff, DocumentStatus, UploadSpec
from personascore.workspace.backend.schemas import AnalysisCreate, ProductSetupOut, ProductUpdate, ProjectCreate, ProjectOut


class Inputs(BaseModel):
    """Reject arguments outside the advertised contract."""

    model_config = ConfigDict(extra="forbid")


class ProjectInput(Inputs):
    """Select the project the operation works on."""

    project_id: str = Field(
        description="Project slug from get_connection or list_projects.",
        examples=["acme-onboarding"],
    )


class WorkspaceInput(Inputs):
    """Select the workspace approved for this connection."""

    org_id: str = Field(description="Workspace slug returned as org_id by get_connection.", examples=["acme"])


class Pagination(Inputs):
    """Only return one page of project records."""

    cursor: str | None = Field(None, max_length=100, description="Pass next_cursor from the previous response.")
    limit: int = Field(50, ge=1, le=100, description="Maximum records to return.")


class WorkspacePage(WorkspaceInput, Pagination):
    """Page through projects available to the connection."""


class ProjectPage(ProjectInput, Pagination):
    """Page through records inside the selected project."""


class NewOperation(Inputs):
    """Make repeat submissions safe across transient failures."""

    request_id: UUID = Field(description="Generate a fresh UUID for a new operation. Reuse it on retries within 24 hours.")


class NewProject(WorkspaceInput, NewOperation, ProjectCreate):
    """Create a project and optionally supply its website and brief."""


class NewJob(ProjectInput, NewOperation):
    """Submit work against the selected project."""


class EditProduct(ProjectInput, ProductUpdate):
    """Replace the current product brief, URL, category, and alternatives."""


class AnalyzeProduct(NewJob, AnalysisCreate):
    """Analyze the project's website or a supplied URL."""


class NewPersona(NewJob, PersonaCreate):
    """Create one customer persona inside the project."""


class PersonaInput(ProjectInput):
    """Select a persona in the project by its semantic ID."""

    persona_id: str = Field(
        description="Persona ID returned by list_personas or create_persona.", examples=["persona:head-of-product"]
    )


class JobInput(ProjectInput):
    """Select a job returned by a start tool."""

    job_id: str = Field(
        description="Job ID returned by the start tool, or run.job.id for website scoring.", examples=["job:research-1"]
    )


class RunInput(ProjectInput):
    """Select a website score run in the project."""

    run_id: str = Field(description="Run ID from start_website_score or list_score_runs.", examples=["run:acme-homepage"])


class CaptureInput(ProjectInput):
    """Select a PDF capture attached to a score run."""

    capture_id: str = Field(description="Capture ID from get_score_run.", examples=["capture:acme-homepage"])


_EXAMPLE_RETRY = "123e4567-e89b-42d3-a456-426614174000"
_EXAMPLE_SUBMISSION = "573e4567-e89b-42d3-a456-426614174001"
_EXAMPLE_PROJECT = {"project_id": "acme-onboarding", "request_id": _EXAMPLE_RETRY}
_EXAMPLE_SCORE: dict[str, JsonValue] = {
    **_EXAMPLE_PROJECT,
    "url": "https://example.com/pricing",
    "scorecard_ids": ["scorecard:first-impression@2"],
}
_EXAMPLE_RESEARCH: dict[str, JsonValue] = {**_EXAMPLE_PROJECT, "persona_id": "persona:head-of-product"}


class QuoteWebsiteScore(NewJob):
    """Price a selected set of published scorecard revisions against one page."""

    model_config = ConfigDict(json_schema_extra={"examples": [_EXAMPLE_SCORE]})
    url: str | None = Field(
        None, max_length=2000, description="HTTP(S) page URL. Omit to use the project's configured website."
    )
    judge_id: str | None = Field(default=None, description="Saved workspace Judge ID.")
    tier: Tier = Field("standard", description="Select standard or premium website grading.")
    scorecard_ids: list[ScorecardRevisionSid] = Field(
        min_length=1,
        max_length=MAX_RUN_CARDS,
        description="Distinct current revision IDs from list_scorecards in evaluation order. Retain each @revision suffix.",
        examples=[["scorecard:first-impression@2"]],
    )


class DocumentUploadInput(NewJob, UploadSpec):
    """Reserve an upload for a file-capable host or an authenticated browser."""


class DocumentInput(ProjectInput):
    """Select a document version inside the project."""

    upload_id: str = Field(pattern="^cap_[a-f0-9]{16}$", description="Document version returned by begin_document_upload.")


class DocumentScore(NewJob):
    """Price a prepared immutable document against exact scorecard revisions."""

    document_id: str = Field(pattern="^cap_[a-f0-9]{16}$", description="Ready document version.")
    scorecard_ids: list[ScorecardRevisionSid] = Field(
        min_length=1, max_length=MAX_RUN_CARDS, description="Current scorecard revisions."
    )
    judge_id: str | None = Field(default=None, description="Saved workspace Judge ID.")
    tier: Tier = Field(default="standard", description="Grading tier.")


class StartDocumentScore(DocumentScore):
    """Approve the maximum quoted for this document and selection."""

    quote_id: str = Field(min_length=1, description="Quote accepted by the caller.")


class StartWebsiteScore(QuoteWebsiteScore):
    """Start paid website scoring, optionally applying a quote the caller already has."""

    model_config = ConfigDict(json_schema_extra={"examples": [{**_EXAMPLE_SCORE, "request_id": _EXAMPLE_SUBMISSION}]})
    quote_id: str | None = Field(
        None,
        min_length=1,
        description="Optional price from quote_website_score for these same inputs. Omit to price and start in one call.",
    )


class QuotePersonaResearch(PersonaInput, NewJob):
    """Price web research for one existing persona."""

    model_config = ConfigDict(json_schema_extra={"examples": [_EXAMPLE_RESEARCH]})


class StartPersonaResearch(QuotePersonaResearch):
    """Start paid research for the persona, optionally applying a quote the caller already has."""

    model_config = ConfigDict(json_schema_extra={"examples": [{**_EXAMPLE_RESEARCH, "request_id": _EXAMPLE_SUBMISSION}]})
    quote_id: str | None = Field(
        None,
        min_length=1,
        description="Optional price from quote_persona_research for this persona. Omit to price and start in one call.",
    )


class ConnectionOut(BaseModel):
    """Scope and permissions the agent can use in subsequent tools."""

    org_id: str = Field(description="Connected workspace slug.")
    project_id: str | None = Field(description="Project slug, or null for a workspace-wide connection.")
    grants: list[AgentGrant] = Field(description="Permissions explicitly approved for this connection.")


class WebsiteQuoteOut(QuoteOut):
    """Website price and the parameters to carry to start_website_score."""

    judge_id: str | None = Field(default=None, description="Selected workspace Judge, if any.")
    url: str | None = Field(description="Quoted page URL, or null to use the project's configured website.")
    tier: Tier = Field(description="Quoted grading tier.")
    scorecard_ids: list[ScorecardRevisionSid] = Field(description="Quoted scorecard revision IDs in order.")


class PersonaResearchQuoteOut(QuoteOut):
    """Research price and the persona to carry into submission."""

    persona_id: str = Field(description="Persona ID priced by this quote.")


class ScorecardChoices(BaseModel):
    """The selectable scorecard revisions returned to the agent."""

    scorecards: list[ScorecardChoice] = Field(description="Current published revisions with their names and IDs.")


class Success(BaseModel):
    """A completed operation with no additional response payload."""

    success: Literal[True] = Field(description="Confirms the action completed.")


@dataclass(frozen=True)
class Operation:
    """Connect a separately typed tool to a fixed domain operation and its effects."""

    name: str
    title: str
    description: str
    inputs: type[BaseModel]
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    path: str
    output: type[BaseModel] | None
    body_fields: frozenset[str] = frozenset()
    quote_action: Literal["score", "research"] | None = None
    destructive: bool = False
    open_world: bool = False
    uses_app_route: bool = False
    resolve_scorecards: bool = False
    response_list: str = "value"
    read_only: bool = False
    echoed_fields: frozenset[str] = frozenset()
    validation_schema: dict[str, Any] = field(init=False, repr=False)
    tool: types.Tool = field(init=False)

    def __post_init__(self) -> None:
        """Keep the protocol descriptor independent of the REST OpenAPI document."""
        input_schema = self.inputs.model_json_schema()
        object.__setattr__(self, "validation_schema", input_schema)
        if self.uses_app_route:
            input_schema = deepcopy(input_schema)
            describe_fields(input_schema, allow_legacy=True)
        object.__setattr__(
            self,
            "tool",
            types.Tool(
                name=self.name,
                title=self.title,
                description=self.description,
                input_schema=input_schema,
                output_schema=output_schema(self.output, semantic_ids=not self.uses_app_route) if self.output else None,
                annotations=types.ToolAnnotations(
                    read_only_hint=self.method == "GET" or self.read_only,
                    idempotent_hint=self.method == "GET"
                    or (not self.uses_app_route and "request_id" in self.inputs.model_fields),
                    destructive_hint=self.destructive,
                    open_world_hint=self.open_world,
                ),
                _meta={"securitySchemes": [{"type": "oauth2", "scopes": ["connect"]}]},
            ),
        )


def output_schema(model: type[BaseModel], *, semantic_ids: bool = True) -> dict[str, Any]:
    """Describe the semantic IDs emitted by public domain operations."""
    shape = model.model_json_schema(mode="serialization")
    if semantic_ids:
        describe_fields(shape)
    return shape


_PROJECT = "/api/v1/projects/{project_id}"
_WORKSPACE = "/api/v1/orgs/{org_id}"


@cache
def operations() -> dict[str, Operation]:
    """Register supported agent tasks explicitly so additions to REST do not change MCP."""
    rows = (
        Operation(
            "list_projects",
            "List projects",
            "Find a project the connected workspace grants you access to.",
            WorkspacePage,
            "GET",
            "/agent/projects/{org_id}",
            Page[ProjectOut],
        ),
        Operation(
            "get_project",
            "Read project",
            "Inspect a project and its product description.",
            ProjectInput,
            "GET",
            _PROJECT,
            ProjectOut,
        ),
        Operation(
            "create_project",
            "Create project",
            "Set up a project. Requires workspace-wide project creation permission.",
            NewProject,
            "POST",
            _WORKSPACE + "/projects",
            ProjectOut,
            frozenset(ProjectCreate.model_fields),
        ),
        Operation(
            "get_product",
            "Read product brief",
            "Read the saved brief and latest proposed website analysis.",
            ProjectInput,
            "GET",
            _PROJECT + "/product",
            ProductSetupOut,
        ),
        Operation(
            "replace_product_brief",
            "Replace product brief",
            "Replace the entire brief. Omitted fields are cleared.",
            EditProduct,
            "PUT",
            _PROJECT + "/product",
            ProjectOut,
            frozenset(ProductUpdate.model_fields),
            destructive=True,
        ),
        Operation(
            "start_product_analysis",
            "Analyze product website",
            "Read the public product website and propose a brief. Poll the returned job, then use get_product.",
            AnalyzeProduct,
            "POST",
            _PROJECT + "/product/analysis",
            JobOut,
            frozenset(AnalysisCreate.model_fields),
            open_world=True,
        ),
        Operation(
            "list_personas",
            "List personas",
            "Find the customer personas defined for a project.",
            ProjectPage,
            "GET",
            _PROJECT + "/personas",
            Page[PersonaOut],
        ),
        Operation(
            "create_persona",
            "Create persona",
            "Save a customer persona from a known role or segment.",
            NewPersona,
            "POST",
            _PROJECT + "/personas",
            PersonaOut,
            frozenset(PersonaCreate.model_fields),
        ),
        Operation(
            "get_persona",
            "Read persona",
            "Read a persona and its most recent grounded research.",
            PersonaInput,
            "GET",
            _PROJECT + "/personas/{persona_id}",
            PersonaDetailOut,
        ),
        Operation(
            "delete_persona",
            "Delete persona",
            "Remove a persona. Previously recorded evaluations remain available.",
            PersonaInput,
            "DELETE",
            _PROJECT + "/personas/{persona_id}",
            Success,
            destructive=True,
        ),
        Operation(
            "get_persona_suggestions",
            "Read persona suggestions",
            "Read persona proposals generated for the project.",
            ProjectInput,
            "GET",
            _PROJECT + "/personas/suggestions",
            PersonaSuggestionsOut,
        ),
        Operation(
            "start_persona_suggestions",
            "Generate persona suggestions",
            "Propose personas based on the product brief. Poll the job and then read its suggestions.",
            NewJob,
            "POST",
            _PROJECT + "/personas/suggestions",
            JobOut,
        ),
        Operation(
            "quote_persona_research",
            "Quote persona research",
            "Get the maximum charge and balance shortfall for research on a persona. This does not start research.",
            QuotePersonaResearch,
            "POST",
            _PROJECT + "/quotes",
            PersonaResearchQuoteOut,
            frozenset({"persona_id"}),
            quote_action="research",
            echoed_fields=frozenset({"persona_id"}),
        ),
        Operation(
            "start_persona_research",
            "Research persona",
            "Start paid research. Poll get_job_status, then read get_persona for the findings.",
            StartPersonaResearch,
            "POST",
            _PROJECT + "/personas/{persona_id}/research",
            JobOut,
            destructive=True,
            open_world=True,
        ),
        Operation(
            "list_scorecards",
            "List runnable scorecards",
            "Get current published revision IDs for scoring or estimating its cost.",
            ProjectInput,
            "GET",
            _PROJECT + "/scorecards",
            ScorecardChoices,
            response_list="scorecards",
        ),
        Operation(
            "request_document_upload",
            "Request a document",
            "Get a signed-in browser link when the host cannot access the file. Poll get_document_status afterwards.",
            NewJob,
            "POST",
            _PROJECT + "/documents/handoff",
            DocumentHandoff,
        ),
        Operation(
            "begin_document_upload",
            "Upload a document",
            "Reserve a native upload. Use the browser link or the host's private transfer metadata.",
            DocumentUploadInput,
            "POST",
            _PROJECT + "/documents",
            DocumentHandoff,
            frozenset({"filename", "size", "sha256"}),
        ),
        Operation(
            "get_document_status",
            "Check document",
            "Check preparation before quoting.",
            DocumentInput,
            "GET",
            _PROJECT + "/documents/{upload_id}",
            DocumentStatus,
        ),
        Operation(
            "complete_document_upload",
            "Finish document upload",
            "Submit transferred bytes for scanning and preparation.",
            DocumentInput,
            "POST",
            _PROJECT + "/documents/{upload_id}/complete",
            DocumentStatus,
        ),
        Operation(
            "quote_document_score",
            "Quote document scoring",
            "Price the ready document against selected scorecards.",
            DocumentScore,
            "POST",
            _PROJECT + "/quotes",
            QuoteOut,
            frozenset({"document_id", "tier", "judge_id", "scorecard_ids"}),
            quote_action="score",
        ),
        Operation(
            "start_document_score",
            "Score a document",
            "Start the quoted document score. Reuse the request ID on retry.",
            StartDocumentScore,
            "POST",
            _PROJECT + "/score-runs",
            ScorecardRunOut,
            frozenset({"document_id", "tier", "judge_id", "scorecard_ids", "quote_id"}),
            destructive=True,
        ),
        Operation(
            "quote_website_score",
            "Quote website scoring",
            "Get the maximum charge and balance shortfall before starting a website score.",
            QuoteWebsiteScore,
            "POST",
            _PROJECT + "/quotes",
            WebsiteQuoteOut,
            frozenset({"url", "tier", "judge_id", "scorecard_ids"}),
            quote_action="score",
            echoed_fields=frozenset({"url", "tier", "judge_id", "scorecard_ids"}),
        ),
        Operation(
            "start_website_score",
            "Score website",
            "Start paid website scoring. Poll get_job_status using job.id, then read get_score_run.",
            StartWebsiteScore,
            "POST",
            _PROJECT + "/score-runs",
            ScorecardRunOut,
            frozenset({"url", "tier", "judge_id", "scorecard_ids", "quote_id"}),
            destructive=True,
            open_world=True,
        ),
        Operation(
            "list_score_runs",
            "List website score runs",
            "Find previous website evaluations and their run IDs.",
            ProjectPage,
            "GET",
            _PROJECT + "/score-runs",
            Page[ScorecardRunOut],
        ),
        Operation(
            "get_score_run",
            "Read website score run",
            "Retrieve scores, evaluation evidence, and capture information for a run.",
            RunInput,
            "GET",
            _PROJECT + "/score-runs/{run_id}",
            ScorecardRunDetailOut,
        ),
        Operation(
            "get_capture_pdf",
            "Download capture PDF",
            "Download the PDF evidence attached to a scoring run.",
            CaptureInput,
            "GET",
            _PROJECT + "/captures/{capture_id}/pdf",
            None,
        ),
        Operation(
            "get_job_status",
            "Check job progress",
            "Get job progress, completion, or failure. Use the same job ID until it is done or failed.",
            JobInput,
            "GET",
            _PROJECT + "/jobs/{job_id}",
            JobOut,
        ),
    )
    return {row.name: row for row in rows}
