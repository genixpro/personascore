# pyright: strict
"""Reading a model answer's citations: which web pages the provider says each statement rests on.

When a model answers with the provider's own search and page tools, the provider returns, beside the answer, the
stretches of the answer's text that rest on a source and the pages behind each stretch (Google calls this
grounding; Pydantic AI hands it over as `TextPart.citations`). The model does not write these, so it cannot invent
one. This module ties them to the statements of an answer written one statement to a line, by position: a citation
belongs to a statement when nearly all of the cited stretch lies on the statement's line.

Nothing here trusts the model for a source. A statement that cannot be found in the answer's text, or that no
citation reaches, simply has no sources; so does every statement under a stretch that runs across several lines,
which says nothing about any one of them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    NativeToolCallPart,
    NativeToolReturnPart,
    TextPart,
    WebCitationSource,
)

# How much of a cited stretch must lie on a statement's line for the citation to be about that statement. A
# stretch the provider placed on one statement lies wholly on its line; the slack is for an offset a character out.
MIN_ON_LINE = 0.8
SEARCH_TOOL = "web_search"


@dataclass(frozen=True)
class CitedPage:
    """One web page the provider cited, as it named it."""

    url: str
    title: str = ""
    excerpts: tuple[str, ...] = ()


def cited_pages(messages: Sequence[ModelMessage], statements: Sequence[str]) -> list[list[CitedPage]]:
    """For each statement, the pages the provider tied to its line, in the order cited, each address once.

    `messages` is a run's whole history; the statements are looked for, as written, in every answer text that
    carries citations.
    """
    texts = [p for m in messages if isinstance(m, ModelResponse) for p in m.parts if isinstance(p, TextPart) and p.citations]
    return [_pages_for(statement, texts) for statement in statements]


def _pages_for(statement: str, texts: list[TextPart]) -> list[CitedPage]:
    found: dict[str, CitedPage] = {}
    for text in texts:
        line = _line_of(text.content, statement)
        if line is None:
            continue
        for citation in text.citations or []:
            anchor = citation.anchor
            # A citation the provider did not place belongs to no statement in particular.
            if anchor is None or not _on_line(line, (anchor.start, anchor.end)):
                continue
            for source in citation.sources:
                if isinstance(source, WebCitationSource) and source.url not in found:
                    found[source.url] = CitedPage(source.url, source.title or "", tuple(source.excerpts))
    return list(found.values())


def _line_of(content: str, statement: str) -> tuple[int, int] | None:
    """Where the line holding `statement` starts and ends in `content`; None if the statement is not there."""
    if not statement.strip():
        return None
    at = content.find(statement)
    if at < 0:
        return None
    end = content.find("\n", at + len(statement))
    return content.rfind("\n", 0, at) + 1, len(content) if end < 0 else end


def _on_line(line: tuple[int, int], cited: tuple[int, int]) -> bool:
    """Whether the cited stretch is about the statement on this line: nearly all of the stretch lies on it."""
    shared = min(line[1], cited[1]) - max(line[0], cited[0])
    length = cited[1] - cited[0]
    return length > 0 and shared >= length * MIN_ON_LINE


def searches_of(messages: Sequence[ModelMessage]) -> list[str]:
    """The web searches the provider reports having run, in order, each once."""
    queries: list[str] = []
    for message in messages:
        if not isinstance(message, ModelResponse):
            continue
        for part in message.parts:
            if isinstance(part, NativeToolCallPart) and part.tool_name == SEARCH_TOOL:
                args = part.args_as_dict() if part.args else {}
                asked = args.get("queries") or ([args["query"]] if args.get("query") else [])
                queries += [q for q in asked if isinstance(q, str) and q.strip()]
    return list(dict.fromkeys(queries))


def searched_pages(messages: Sequence[ModelMessage]) -> list[CitedPage]:
    """The pages the provider's searches returned, in order, each once: what its search found, cited or not.

    Never a statement's source by itself. A structured figure whose line the provider tied to nothing may be checked
    against these, because its quotes must then be found on the page itself.
    """
    pages: dict[str, CitedPage] = {}
    for message in messages:
        if not isinstance(message, ModelResponse):
            continue
        for part in message.parts:
            if not isinstance(part, NativeToolReturnPart) or part.tool_name != SEARCH_TOOL:
                continue
            results: object = part.content
            if not isinstance(results, list):
                continue
            for result in results:  # pyright: ignore[reportUnknownVariableType]
                if not isinstance(result, dict):
                    continue
                uri, title = result.get("uri"), result.get("title")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
                if isinstance(uri, str) and uri and uri not in pages:
                    pages[uri] = CitedPage(uri, title if isinstance(title, str) else "")
    return list(pages.values())
