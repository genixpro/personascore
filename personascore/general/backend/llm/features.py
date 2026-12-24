# pyright: strict
"""Report operator configuration without constructing a model or exposing credentials."""

from personascore.general.backend.config import STANDARD_PANEL, Settings


def missing_setting(settings: Settings, route: str) -> str | None:
    """Return a setting name safe to show to an operator."""
    provider, separator, model = route.partition(":")
    if route.startswith("gpt-"):
        return None if settings.openai_api_key else "OPENAI_API_KEY"
    if route == STANDARD_PANEL and not settings.openai_api_key:
        return "OPENAI_API_KEY"
    if route == STANDARD_PANEL or not separator:
        return None if settings.gcp_project else "GCP_PROJECT"
    # Qualified routes use credentials owned by one provider, including custom endpoints.
    requirements = {
        "openai": ("OPENAI_API_KEY", settings.openai_api_key),
        "gemini": ("GEMINI_API_KEY", settings.gemini_api_key),
        "anthropic": ("ANTHROPIC_API_KEY", settings.anthropic_api_key),
        "compatible": ("COMPATIBLE_BASE_URL", settings.compatible_base_url),
    }
    if provider not in requirements or not model:
        return "a supported provider and model name"
    name, value = requirements[provider]
    return None if value.strip() else name


def feature_issues(settings: Settings, *, grade: str | None = None, verify_worker: bool = False) -> dict[str, str | None]:
    """Check optional roles independently. Legacy hosted credentials can be worker-only."""
    portable = settings.deployment_preset in ("local", "self-hosted")
    if not portable and not verify_worker:
        return dict.fromkeys(("scoring", "research", "artwork", "calibration"))
    grade = grade or settings.standard_model
    scoring = missing_setting(settings, grade)
    if grade.startswith("compatible:") and not settings.compatible_pdf_input:
        scoring = "COMPATIBLE_PDF_INPUT for a PDF-capable endpoint"
    # A chat-completions endpoint provides no standard contract for returning grounded web citations.
    research_model = settings.research_model
    research = missing_setting(settings, research_model)
    if research_model.startswith(("compatible:", "openai:", "gpt-")):
        research = "MODEL_RESEARCH or MODEL_ANALYSIS with cited web search and fetch"
    # Artwork and calibration have independently configured model capabilities.
    embedding = settings.model_embedding or ""
    image = settings.image_generation_model
    artwork = (
        missing_setting(settings, image)
        if "gemini" in image and "image" in image
        else "IMAGE_GENERATION_MODEL with image output"
    )
    calibration = (
        missing_setting(settings, embedding)
        if embedding.startswith(("openai:", "gemini:", "compatible:"))
        else "MODEL_EMBEDDING"
    )
    if not embedding and not portable:
        calibration = None if settings.gcp_project else "GCP_PROJECT"
    return {
        "scoring": scoring,
        "research": research,
        "artwork": artwork,
        "calibration": calibration,
    }
