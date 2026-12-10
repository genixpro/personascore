# pyright: strict
"""Installation settings owned by the application runtime."""

from typing import Literal

from pydantic import BaseModel, Field

from personascore.general.backend.config_sources import REPO_ROOT


class PlatformSettings(BaseModel):
    """Settings declared in the `[deployment]` section."""

    runtime_environment: Literal["local", "cloud"] = Field(
        default="local",
        description="Where the app runs: `local` or `cloud`. Developer shortcuts such as `auth_dev_user` work "
        "only when this is `local`.",
    )
    deployment_preset: Literal["local", "self-hosted", "gcp"] | None = Field(
        default=None, description="Deployment defaults. Omit to retain an existing installation's behavior."
    )
    gcp_project: str = Field(
        default="",
        description="Google Cloud project id for Vertex AI, Cloud Tasks and Cloud Run jobs, and the Firebase project "
        "whose ID tokens the API accepts.",
    )
    work_region: str = Field(default="us-central1", description="Google Cloud region of the task queue and worker job.")


class WebSettings(BaseModel):
    """Settings declared in the `[web]` section."""

    public_origin: str | None = Field(default=None, description="Canonical browser, API and MCP origin.")
    mcp_proxy_host: str | None = Field(default=None, description="Exact backend Host used by the trusted hosting proxy.")
    pscore_api_port: int = Field(default=8470, ge=1, le=65535, description="Local API port.")
    pscore_web_port: int = Field(default=5470, ge=1, le=65535, description="Local web port for MCP client discovery.")
    cors_origins: list[str] = Field(
        default_factory=list[str], description="Browser origins allowed to call the API cross-origin."
    )
    static_dir: str = Field(
        default=str(REPO_ROOT / "dist"), description="Folder of the built web app the API serves, if it exists."
    )
    public_api_requests_per_minute: int = Field(
        default=120, ge=1, description="Public API request limit shared by workspace keys."
    )
    agentmail_api_key: str = Field(default="", repr=False, description="AgentMail credential for team invitations.")
    agentmail_inbox_id: str = Field(default="", description="Persona Score invitation sender inbox.")


class LimitSettings(BaseModel):
    """Settings declared in the `[limits]` section."""

    max_projects_per_workspace: int = Field(default=5, description="Most projects one workspace may hold.")
    max_personas_per_project: int = Field(default=12, description="Most personas one project may hold.")
    max_character_runs_per_day: int = Field(default=60, description="Daily character generation limit per workspace.")
    max_avatar_runs_per_day: int = Field(
        default=40,
        description="Scorecard avatars one workspace may start in 24 hours: the brake on what the icons cost.",
    )
    max_score_runs_per_day: int = Field(
        default=20, description="Most scoring runs one workspace may start in any 24 hours, across its projects."
    )
    max_persona_suggestion_runs_per_day: int = Field(
        default=40, description="Most persona suggestion runs a workspace may start in 24 hours."
    )
    max_product_analyses_per_day: int = Field(
        default=40, description="Most product analyses a workspace may start in 24 hours."
    )
    max_scorecard_drafts_per_day: int = Field(
        default=40, description="Most scorecard drafts a workspace may start in 24 hours."
    )
    max_ai_improvements_per_day: int = Field(
        default=20, description="Most AI writes improvements one workspace may start in any 24 hours."
    )
    max_research_runs_per_day: int = Field(
        default=30, description="Most persona research runs one workspace may start in any 24 hours."
    )
