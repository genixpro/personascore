"""Doubles for research tests: a model that answers as a provider with web tools does, citations included."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from pydantic_ai.messages import (
    Citation,
    ContentCitationAnchor,
    ModelMessage,
    ModelResponse,
    NativeToolCallPart,
    TextPart,
    WebCitationSource,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from personascore.general.backend.llm.llm_testing import fast_retry
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import Store
from personascore.personas.backend.research import QuickResearch

LINK = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/"
"""How Google's search names a source: a link on its own redirect service, followed here by a made-up token."""

# The page each redirect token in these tests stands for.
PAGES = {
    f"{LINK}thread": "https://www.reddit.com/r/ProductManagement/comments/1/tracking/",
    f"{LINK}blog": "https://userpilot.com/blog/mixpanel-vs-amplitude/",
    f"{LINK}pricing": "https://justpricing.com/mixpanel-pricing",
}


async def locate(url: str) -> str | None:
    """Where a test's redirect link leads, in place of asking the redirect service."""
    return PAGES.get(url)


def answer(
    *,
    pains: Sequence[str] = (),
    triggers: Sequence[str] = (),
    objections: Sequence[str] = (),
    demographics: Sequence[str] = (),
    psychographics: Sequence[str] = (),
    tools: Sequence[str] = (),
    buying_steps: Sequence[str] = (),
    role_summary: str = "Owns the roadmap and answers for adoption.",
) -> QuickResearch:
    """A research answer with these statements."""
    return QuickResearch(
        role_summary,
        pains=list(pains),
        triggers=list(triggers),
        objections=list(objections),
        demographics=list(demographics),
        psychographics=list(psychographics),
        tools=list(tools),
        buying_steps=list(buying_steps),
    )


def lines_of(output: QuickResearch) -> str:
    """`output` as the model is asked to write it: a labelled line for the role and one for each statement."""
    labelled = [("ROLE", output.role_summary)]
    labelled += [("PAIN", s) for s in output.pains]
    labelled += [("TRIGGER", s) for s in output.triggers]
    labelled += [("OBJECTION", s) for s in output.objections]
    labelled += [("DEMOGRAPHIC", s) for s in output.demographics]
    labelled += [("DEMOGRAPHIC_DATA", s) for s in output.demographic_data]
    labelled += [("PSYCHOGRAPHIC", s) for s in output.psychographics]
    labelled += [("PSYCHOGRAPHIC_DATA", s) for s in output.psychographic_data]
    labelled += [("TOOL", s) for s in output.tools]
    labelled += [("BUYING", s) for s in output.buying_steps]
    return "\n".join(f"{label}: {statement}" for label, statement in labelled)


def provider_response(
    output: QuickResearch,
    cites: Mapping[str, Sequence[str]],
    *,
    searches: Sequence[str] = (),
    titles: Mapping[str, str] | None = None,
    excerpts: Mapping[str, list[str]] | None = None,
) -> ModelResponse:
    """`output` as a provider with web tools returns it: its lines, a citation per cited statement, the searches run.

    `cites` maps a statement to the links the provider ties to it; a statement left out is tied to nothing.
    """
    text = lines_of(output)
    citations: list[Citation] = []
    for statement, links in cites.items():
        # As Google places them: from the line's label to the end of the statement.
        at, end = text.rindex("\n", 0, text.index(statement)) + 1, text.index(statement) + len(statement)
        citations.append(
            Citation(
                sources=[
                    WebCitationSource(link, title=(titles or {}).get(link), excerpts=(excerpts or {}).get(link, []))
                    for link in links
                ],
                anchor=ContentCitationAnchor(start=at, end=end),
            )
        )
    asked = [NativeToolCallPart(tool_name="web_search", args={"queries": list(searches)})] if searches else []
    return ModelResponse(parts=[*asked, TextPart(text, citations=citations)])


def researching(response: ModelResponse, store: Store | None = None) -> tuple[LlmRun, list[list[ModelMessage]]]:
    """An LlmRun whose model gives `response` to every request, and the messages each request carried."""
    seen: list[list[ModelMessage]] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(list(messages))
        return response

    return LlmRun(store, model=FunctionModel(respond), retry=fast_retry()), seen
