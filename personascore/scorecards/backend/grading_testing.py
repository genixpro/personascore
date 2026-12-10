"""Offline grader that answers exactly the criteria carried by each request."""

import json

from pydantic_ai import ModelResponse, ToolCallPart
from pydantic_ai.messages import ModelRequest, UserPromptPart
from pydantic_ai.models.function import FunctionModel

from personascore.general.backend.llm.ledger import batch_row_id
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import Store
from personascore.scorecards.backend.grading import Finding, Grade


def replying_with_findings(
    findings: list[Finding], *, store: Store | None = None, scores_by_slot: tuple[int, ...] = ()
) -> LlmRun:
    by_criterion = {finding.criterion: finding for finding in findings}

    async def respond(messages, info):
        request = messages[-1]
        assert isinstance(request, ModelRequest)
        (part,) = [p for p in request.parts if isinstance(p, UserPromptPart)]
        assert isinstance(part.content, list)
        prompt = next(p for p in part.content if isinstance(p, str))
        criteria, _ = json.JSONDecoder().raw_decode(prompt.split("\nCriteria:\n", 1)[1])
        selected = [by_criterion[c["id"]] for c in criteria]
        if scores_by_slot:
            slot = int(batch_row_id.get().split("-group-", 1)[0].rsplit("-", 2)[1])
            selected = [finding.model_copy(update={"score": scores_by_slot[slot]}) for finding in selected]
        grade = Grade(findings=selected)
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, grade.model_dump())])

    return LlmRun(store, model=FunctionModel(respond))
