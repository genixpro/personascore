# pyright: strict
"""The model slots and request grouping that define how a Judge grades one card."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from personascore.general.backend.config import SAMPLES_PER_MODEL, STANDARD_MODELS, STANDARD_PANEL, ModelEffort, Settings


class JudgeModel(BaseModel):
    """One model's contribution to the final mean."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    model: str = Field(min_length=1, description="Provider model identifier.")
    effort: ModelEffort = Field(description="Effective reasoning level for this model.")
    repeats: int = Field(ge=1, description="Required complete samples from this model.")


class JudgeConfiguration(BaseModel):
    """Execution parameters pinned together when a Judge is quoted."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    models: tuple[JudgeModel, ...] = Field(min_length=1, description="Ordered grading model entries.")
    criteria_per_call: int = Field(ge=1, description="Maximum rubric criteria in each grading request.")

    @classmethod
    def standard(cls, settings: Settings) -> JudgeConfiguration:
        """Resolve the legacy panel's effective provider-specific settings."""
        if settings.standard_model != STANDARD_PANEL:
            single = JudgeModel(
                model=settings.standard_model, effort=settings.effort_analysis, repeats=settings.grade_repeats
            )
            return cls(models=(single,), criteria_per_call=settings.grading_criteria_per_call)
        return cls.standard_terms(settings.effort_analysis, settings.grading_criteria_per_call)

    @classmethod
    def premium(cls, settings: Settings) -> JudgeConfiguration:
        """Pin the provider and sample count for the built-in Premium Judge."""
        entry = JudgeModel(
            model=settings.premium_model or settings.model_analysis,
            effort=settings.premium_effort,
            repeats=settings.grade_repeats,
        )
        return cls(models=(entry,), criteria_per_call=settings.grading_criteria_per_call)

    @classmethod
    def standard_terms(cls, reasoning: ModelEffort, criteria_per_call: int) -> JudgeConfiguration:
        """Reconstruct historical Standard using only the terms persisted on that run."""
        models: list[JudgeModel] = []
        # Keep each hosted panel member's effective reasoning setting in its recorded slot.
        for name in STANDARD_MODELS:
            effort = reasoning
            if name == "gpt-6-luna":
                effort = "medium"
            elif name.startswith("gemini") and effort in ("xhigh", "max"):
                effort = "high"
            models.append(JudgeModel(model=name, effort=effort, repeats=SAMPLES_PER_MODEL))
        return cls(models=tuple(models), criteria_per_call=criteria_per_call)
