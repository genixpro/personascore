"""A scripted model for AI improvement tests: it writes the candidates a test lists and judges them by a table.

One `LlmRun` answers both agents, told apart by how each asks for its answer: the judge through an output tool, the
generator as JSON text. Judging runs several requests at once, so its answers cannot be scripted in order; instead
each is looked up by the headline in the content being judged.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic_ai import ModelOverloadedError, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.messages import ModelMessage, UserPromptPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from personascore.general.backend.llm.llm_testing import fast_retry
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import Store


def hero(headline: str, idea: str = "") -> dict[str, Any]:
    """One candidate of the sample hero format, as the generator would write it."""
    return {
        "idea": idea or f"Tries: {headline}",
        "content": {"headline": headline, "subheadline": "Set up in an afternoon."},
    }


@dataclass
class Script:
    """What a scripted run was asked: every generator prompt and every judge prompt, in the order they arrived."""

    llm: LlmRun
    written: list[str] = field(default_factory=list[str])
    judged: list[str] = field(default_factory=list[str])


def scripted(
    rounds: Sequence[Sequence[dict[str, Any]] | str],
    scores: Mapping[str, int | Sequence[int]],
    *,
    store: Store | None = None,
    criteria: Sequence[str] = ("relevance", "proof"),
    judge_down: bool = False,
) -> Script:
    """An LlmRun that writes `rounds` in turn and scores content by the headline it contains.

    A round is the candidates to answer with, or a string to answer with as it is (text that is not JSON). When the
    rounds run out the generator answers with no candidates. `scores` gives each headline's score: one number for
    every grading, or a list giving one scorecard's score in each check in turn (the last repeats). A headline not
    listed scores 50. With `judge_down`, every judging request finds the model overloaded.
    """
    pending = list(rounds)
    asked: Counter[tuple[str, str]] = Counter()
    script = Script(llm=LlmRun())

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        prompt = next(str(p.content) for p in messages[-1].parts if isinstance(p, UserPromptPart))
        if not info.output_tools:
            script.written.append(prompt)
            answer = pending.pop(0) if pending else []
            return ModelResponse(parts=[TextPart(answer if isinstance(answer, str) else json.dumps({"candidates": answer}))])
        script.judged.append(prompt)
        if judge_down:
            raise ModelOverloadedError("test-model", "overloaded")
        content = prompt.split("The content:")[1]
        headline = next((h for h in scores if json.dumps(h) in content), "")
        # The rubric tells the scorecards apart, so each one's own checks of one candidate are counted in turn.
        key = (headline, prompt.split("What it is:")[0])
        given = scores.get(headline, 50)
        score = given if isinstance(given, int) else given[min(asked[key], len(given) - 1)]
        asked[key] += 1
        answers = [
            {"criterion": c, "score": score, "evidence": f"Noticed in {headline}.", "improvement": f"Sharpen {c}."}
            for c in criteria
        ]
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"answers": answers})])

    script.llm = LlmRun(store, model=FunctionModel(respond), retry=fast_retry())
    return script
