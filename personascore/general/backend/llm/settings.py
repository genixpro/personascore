# pyright: strict
"""Installation settings owned by llm."""

from typing import Literal

from pydantic import BaseModel, Field

type ModelEffort = Literal["low", "medium", "high", "xhigh", "max"]


class ModelSettings(BaseModel):
    """Settings declared in the `[models]` section."""

    model_embedding: str | None = Field(
        default=None, description="Provider-qualified embedding model for rubric calibration."
    )
    compatible_pdf_input: bool = Field(
        default=False, description="Compatible chat endpoint accepts PDFs and structured grades."
    )
    standard_judge_model: str | None = Field(default=None, description="Single judge to pin on new Standard quotes.")
    premium_model: str | None = Field(default=None, description="Premium model override; defaults to analysis model.")
    premium_effort: ModelEffort = Field(default="high", description="Premium reasoning effort.")
    vertex_region: str = Field(
        default="global", description="Vertex AI region Claude is called in, e.g. `global` or `us-east5`."
    )
    model_extract: str = Field(
        default="gemini-3.8-flash",
        description="Model id (Gemini or Claude) for structuring and other calls that name no model.",
    )
    image_generation_model: str = Field(
        default="gemini-3.1-flash-image", description="Vertex image model for persona portraits and scorecard avatars."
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
    anthropic_api_key: str = Field(default="", repr=False, description="Operator key for the direct Anthropic API.")
    gemini_api_key: str = Field(default="", repr=False, description="Operator key for the direct Gemini API.")
    compatible_base_url: str = Field(default="", repr=False, description="Operator-owned OpenAI-compatible chat endpoint.")
    compatible_api_key: str = Field(default="", repr=False, description="Key scoped to the compatible endpoint.")
    openai_api_key: str = Field(
        default="", repr=False, description="Worker project key for OpenAI grading, on demand and through the Batch API."
    )
    model_analysis: str = Field(
        default="gemini-3.8-flash",
        description="Model id for card authoring and fallback for persona research.",
    )
    model_research: str | None = Field(
        default=None,
        description="Model id for persona research. Uses the analysis model when omitted. "
        "Set it on both the API and worker when deploying them separately.",
    )
    parallel_api_key: str = Field(
        default="",
        repr=False,
        description="Parallel Search credential. Enables targeted evidence searches for persona research.",
    )
    gemini_location: str = Field(
        default="global", description="Vertex AI location Gemini models are called in, when a model id names one."
    )
    effort_extract: ModelEffort = Field(
        default="medium",
        description="Effort level (`low`, `medium`, `high`, `xhigh`, `max`; Gemini's thinking level, capped at `high`) "
        "for calls that name none.",
    )
    effort_analysis: ModelEffort = Field(
        default="medium",
        description="Effort level (`low`, `medium`, `high`, `xhigh`, `max`) for research, authoring and grading calls.",
    )
    vertex_access_token: str | None = Field(
        default=None,
        repr=False,
        description="Local development only: a short-lived access token from `gcloud auth print-access-token`, "
        "for machines with no application default credentials. None uses the default credentials.",
    )
    grade_repeats: int = Field(
        default=2,
        ge=1,
        description="Number of direct grades for premium and legacy single-model evaluations.",
    )
