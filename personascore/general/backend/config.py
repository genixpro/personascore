# pyright: strict
"""The app's settings, read from the environment and the repository's `.env` file.

Each field is set by the upper-case environment variable of the same name (`MONGODB_URI`, `STRIPE_SECRET_KEY`).
Defaults suit a local checkout; the cloud deployment sets the rest in `infrastructure/`.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Settings validate before the web server opens its port. Keep the accepted values local so
# reading environment variables does not initialize the model framework in that process.
type ModelEffort = Literal["low", "medium", "high", "xhigh", "max"]

# This identifier pins the model set, sample order and billing contract on each quote and run.
STANDARD_MODELS = ("gpt-6-luna", "claude-haiku-5-5", "gemini-3.1-flash-lite")
SAMPLES_PER_MODEL = 3
STANDARD_SAMPLES = len(STANDARD_MODELS) * SAMPLES_PER_MODEL
STANDARD_PANEL = " + ".join(STANDARD_MODELS) + " (3 each)"

REPO_ROOT = Path(__file__).resolve().parents[3]  # <repo>/personascore/general/backend/config.py

type DataBackend = Literal["filesystem", "mongodb", "postgresql", "sqlite"]


class Settings(BaseSettings):
    """Every setting the API and the worker read, in one place.

    Read once per process through `get_settings()`. Unknown variables in `.env` are ignored, so the file can
    also hold pscore's and other tools' settings.
    """

    model_config = SettingsConfigDict(env_file=(REPO_ROOT / ".env"), extra="ignore")

    env: str = Field(
        default="local",
        description="Where the app runs: `local` or `cloud`. Developer shortcuts such as `auth_dev_user` work "
        "only when this is `local`.",
    )

    public_api_requests_per_minute: int = Field(
        default=120, ge=1, description="Public API request limit shared by workspace keys."
    )
    agentmail_api_key: str = Field(default="", repr=False, description="AgentMail credential for team invitations.")
    agentmail_inbox_id: str = Field(default="", description="Persona Score invitation sender inbox.")
    stripe_mode: Literal["test", "live"] = Field(default="test", description="Stripe environment for score purchases.")
    stripe_secret_key: str = Field(default="", repr=False, description="Stripe API key for the selected mode.")
    stripe_webhook_secret: str = Field(default="", repr=False, description="Signing secret for this Stripe endpoint.")
    mcp_origin: str | None = Field(default=None, description="Canonical public origin serving MCP and owner consent.")
    mcp_proxy_host: str | None = Field(default=None, description="Exact backend Host used by the trusted hosting proxy.")
    pscore_web_port: int = Field(default=5470, description="Local web port for MCP client discovery.")
    billing_origin: str = Field(default="http://localhost:5470", description="Trusted app origin for Checkout returns.")
    premium_model: str | None = Field(default=None, description="Premium model override; defaults to analysis model.")
    premium_effort: ModelEffort = Field(default="high", description="Premium reasoning effort.")

    @property
    def checkout_mode(self) -> Literal["disabled", "test", "live"]:
        """Enable payments only when both credentials and the configured return origin match the mode."""
        if not self.stripe_secret_key.startswith((f"sk_{self.stripe_mode}_", f"rk_{self.stripe_mode}_")):
            return "disabled"
        if not self.stripe_webhook_secret.startswith("whsec_"):
            return "disabled"
        if self.stripe_mode == "live" and not self.billing_origin.startswith("https://"):
            return "disabled"
        return self.stripe_mode

    @property
    def agent_origin(self) -> str:
        """Use a configured canonical origin for OAuth even behind a proxy with a different Host."""
        if self.mcp_origin:
            return self.mcp_origin.rstrip("/")
        if self.env == "cloud":
            if self.billing_origin.startswith("https://"):
                return self.billing_origin.rstrip("/")
            raise ValueError("Set MCP_ORIGIN to the HTTPS origin of this deployment.")
        return f"http://localhost:{self.pscore_web_port}"

    def vertex_project(self) -> str:
        """Require the operator to choose a billing project before a live provider can load credentials."""
        if not self.gcp_project.strip():
            raise ValueError("Set GCP_PROJECT to your own Vertex AI project before starting a paid job.")
        return self.gcp_project

    # storage
    data_backend: DataBackend | None = Field(default=None, description="Repository storage engine.")
    data_root: Path = Field(default=Path(".local/data"), description="Filesystem repository directory.")
    sqlite_path: Path = Field(default=Path(".local/personascore_dev.sqlite3"), description="SQLite database path.")
    postgresql_url: str = Field(default="", repr=False, description="PostgreSQL connection URI.")

    @property
    def selected_data_backend(self) -> DataBackend:
        """Keep explicitly configured MongoDB installations and hosted defaults on MongoDB."""
        if self.data_backend:
            return self.data_backend
        if self.env != "local" or {"mongodb_uri", "mongodb_db"} & self.model_fields_set:
            return "mongodb"
        return "filesystem"

    mongodb_uri: str = Field(default="mongodb://localhost:27017", description="MongoDB connection string.")
    mongodb_db: str = Field(
        default="personascore_dev", description="Database name. `pscore dev` writes one into `.env` for local work."
    )
    files_backend: str = Field(
        default="local",
        description="Where stored files are kept: `local` (a folder, `files_root`) or `gcs` (the bucket `gcs_bucket`).",
    )
    files_root: str = Field(
        default=str(REPO_ROOT / ".local" / "files"),
        description="Folder for stored files when `files_backend` is `local`.",
    )
    gcs_bucket: str = Field(
        default="personascore-files", description="Cloud Storage bucket for stored files when `files_backend` is `gcs`."
    )

    gcp_project: str = Field(
        default="",
        description="Google Cloud project id for Vertex AI, Cloud Tasks and Cloud Run jobs, and the Firebase project "
        "whose ID tokens the API accepts.",
    )
    vertex_region: str = Field(
        default="global", description="Vertex AI region Claude is called in, e.g. `global` or `us-east5`."
    )
    # A model id starting `gemini` runs on Gemini, any other on Claude (llm/runtime.py).
    model_extract: str = Field(
        default="gemini-3.8-flash",
        description="Model id (Gemini or Claude) for structuring and other calls that name no model.",
    )
    model_portrait: str = Field(
        default="gemini-3.1-flash-image", description="Vertex image model for persona portraits and scorecard avatars."
    )
    max_character_runs_per_day: int = Field(default=60, description="Daily character generation limit per organization.")
    max_avatar_runs_per_day: int = Field(
        default=40,
        description="Scorecard avatars one organization may start in 24 hours: the brake on what the icons cost.",
    )
    grading_batch_min_cards: int = Field(
        default=6,
        ge=1,
        description="Fewest scorecards in one Standard run that send its grades to the provider Batch APIs. Smaller "
        "runs grade on demand so the person who started them sees scores in minutes; batch is cheaper but can take "
        "hours. Kept low enough that an on-demand run finishes well inside the job time limit (work/jobs.py).",
    )
    grading_batch_region: str = Field(default="us-east5", description="Regional Vertex partner-model Batch endpoint.")
    judge_models: list[str] | None = Field(
        default=None, description="Models enabled for custom Judges. Defaults to every model with benchmark measurements."
    )
    grading_criteria_per_call: int = Field(
        default=1, ge=1, description="Maximum number of scorecard criteria judged in one model request."
    )
    grading_batch_bucket: str | None = Field(
        default=None, description="Private Vertex Batch bucket for local work; defaults to the project's artifacts bucket."
    )
    openai_api_key: str = Field(
        default="", repr=False, description="Worker project key for OpenAI grading, on demand and through the Batch API."
    )
    model_analysis: str = Field(
        default="gemini-3.8-flash",
        description="Model id (Gemini or Claude) for research and card authoring.",
    )
    gemini_location: str = Field(
        default="global", description="Vertex AI location Gemini models are called in, when a model id names one."
    )
    # Claude's own levels (Pydantic AI's AnthropicEffort), so an unknown one fails at start-up, not on every request.
    effort_extract: ModelEffort = Field(
        default="medium",
        description="Effort level (`low`, `medium`, `high`, `xhigh`, `max`; Gemini's thinking level, capped at `high`) "
        "for calls that name none.",
    )
    effort_analysis: ModelEffort = Field(
        default="medium",
        description="Effort level (`low`, `medium`, `high`, `xhigh`, `max`) for research, authoring and grading calls.",
    )
    # Local development only: a short-lived token from `gcloud auth print-access-token`, for machines
    # with no application default credentials. In the cloud the service account is used.
    vertex_access_token: str | None = Field(
        default=None,
        description="Local development only: a short-lived access token from `gcloud auth print-access-token`, "
        "for machines with no application default credentials. None uses the default credentials.",
    )

    # sign-in (Firebase web config is public by design: the browser receives it from /api/config, and access
    # is enforced by Firebase Auth rules, not by keeping the key secret)
    firebase_api_key: str = Field(
        default="", description="Firebase web API key, sent to the browser by /api/config. Public by design."
    )
    firebase_auth_domain: str = Field(default="", description="Firebase Auth domain the browser signs in through.")
    firebase_app_id: str = Field(default="", description="Firebase web app id sent to the browser.")
    auth_dev_user: str | None = Field(
        default=None,
        description="Local only: skip sign-in and act as this email address. Ignored unless `env` is `local`.",
    )

    # background work (see personascore.general.backend.work).
    work_backend: str = Field(
        default="local",
        description="How background work runs: `local` on this process's event loop, `memory` held for tests, "
        "`cloud_tasks` handed to Cloud Tasks, which starts the worker job for each task.",
    )
    work_queue: str = Field(
        default="project-work", description="Cloud Tasks queue name when `work_backend` is `cloud_tasks`."
    )
    work_service_account: str | None = Field(
        default=None,
        description="Service account email Cloud Tasks uses to start the worker job. None means "
        "`app-runtime@<gcp_project>.iam.gserviceaccount.com`.",
    )
    worker_job: str = Field(
        default="personascore-worker", description="Cloud Run job that runs one task of background work."
    )
    region: str = Field(default="us-central1", description="Google Cloud region of the work queue and the worker job.")

    # page capture (see personascore.sites.backend.browser)
    document_origin: str | None = Field(
        default=None, pattern=r"^https://[a-z0-9.-]+[.]run[.]app$", description="Private scanner and renderer origin."
    )
    local_document_port: int | None = Field(
        default=None, ge=1, le=65535, description="Loopback renderer port in local development."
    )
    quarantine_bucket: str | None = Field(default=None, description="Private unscanned document bucket.")
    capture_origin: str | None = Field(
        default=None,
        pattern=r"^https://[a-z0-9-]+[.]([a-z0-9-]+[.])?run[.]app$",
        description="IAM-authenticated Cloud Run service used to isolate web captures.",
    )
    capture_in_container: bool = Field(
        default=False,
        description="Set where the capture browser runs inside a container: Chromium cannot set up its own sandbox "
        "there, so it starts without one and the container, with no credentials, is the sandbox.",
    )

    # per-organization caps: a brake on model spend beside billing, which prices each run
    max_projects_per_org: int = Field(default=5, description="Most projects one organization may hold.")
    directory_reviewer_uids: list[str] = Field(
        default_factory=list, description="User ids permitted to review directory submissions."
    )
    max_personas_per_project: int = Field(default=12, description="Most personas one project may hold.")
    max_score_runs_per_day: int = Field(
        default=20, description="Most scoring runs one organization may start in any 24 hours, across its projects."
    )
    max_suggestion_runs_per_day: int = Field(
        default=40,
        description="Most website readings, and most persona suggestion runs, one organization may start in 24 hours.",
    )
    max_scorecard_drafts_per_day: int = Field(
        default=40, description="Most scorecard questions the model may propose for one organization in 24 hours."
    )
    max_optimizations_per_day: int = Field(
        default=20, description="Most content optimizations one organization may start in any 24 hours."
    )
    max_research_runs_per_day: int = Field(
        default=30, description="Most persona research runs one organization may start in any 24 hours."
    )

    # scoring (see personascore.scorecards.backend)
    grade_repeats: int = Field(
        default=2,
        ge=1,
        description="Number of direct grades for premium and legacy single-model evaluations.",
    )

    # live updates (see personascore.general.backend.events)
    events_mode: str = Field(
        default="auto",
        description="How the live event stream learns of changes: `auto` follows a MongoDB change stream where "
        "the server supports one and polls otherwise; `poll` always polls.",
    )
    events_stream_seconds: float = Field(
        default=50,
        description="Seconds an event stream stays open before it ends and the browser reconnects. Kept under "
        "Firebase Hosting's 60-second request limit.",
    )
    # Firebase Hosting buffers streamed responses, so in the cloud the browser opens the stream on
    # the Cloud Run address directly. Sign-in is a bearer token, never a cookie, so allowing
    # `cors_origins` grants nothing a page could ride on.
    events_origin: str | None = Field(
        default=None,
        description="Origin the browser opens the event stream on, e.g. the Cloud Run address, because Firebase "
        "Hosting buffers streamed responses. None uses the page's own origin.",
    )
    cors_origins: list[str] = Field(
        default_factory=list[str], description="Browser origins allowed to call the API cross-origin."
    )

    static_dir: str = Field(
        default=str(REPO_ROOT / "dist"), description="Folder of the built web app the API serves, if it exists."
    )


@lru_cache
def get_settings() -> Settings:
    """The settings for this process, read once.

    Cached, so the environment and `.env` are read on the first call only and later changes to them are not seen.
    Route tests swap settings with `app.dependency_overrides[get_settings]` (FastAPI routes take it as a dependency)
    rather than by editing the environment, which the cached instance would not see.
    """
    return Settings()
