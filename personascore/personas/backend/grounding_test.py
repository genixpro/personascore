"""Reading citations: a statement gets the pages the provider tied to its own line, and no others."""

from __future__ import annotations

import pytest
from pydantic_ai.messages import (
    Citation,
    ContentCitationAnchor,
    DocumentCitationSource,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    NativeToolCallPart,
    NativeToolReturnPart,
    TextPart,
    UserPromptPart,
    WebCitationSource,
)

from personascore.personas.backend.grounding import CitedPage, cited_pages, searched_pages, searches_of

pytestmark = pytest.mark.unit

A, B, C = "https://a.example/1", "https://b.example/2", "https://c.example/3"


def _cite(text: str, stretch: str, *urls: str, title: str = "") -> Citation:
    """A citation of `stretch`, which must occur in `text`, backed by these pages."""
    at = text.index(stretch)
    anchor = ContentCitationAnchor(start=at, end=at + len(stretch))
    return Citation(sources=[WebCitationSource(u, title=title or None) for u in urls], anchor=anchor)


def _answer(text: str, *citations: Citation) -> list[ModelMessage]:
    return [
        ModelRequest(parts=[UserPromptPart("research")]),
        ModelResponse(parts=[TextPart(text, citations=list(citations))]),
    ]


def test_each_statement_gets_the_pages_cited_for_its_own_line():
    first, second = "Tracking breaks without warning.", "Setup eats a whole sprint."
    text = f"1. PAIN: {first}\n2. PAIN: {second}"
    # As Google places them: from the label, and without the full stop.
    messages = _answer(text, _cite(text, f"PAIN: {first[:-1]}", A, B), _cite(text, f"PAIN: {second[:-1]}", C))
    assert cited_pages(messages, [first, second]) == [[CitedPage(A), CitedPage(B)], [CitedPage(C)]]


def test_a_statement_no_citation_reaches_has_no_pages():
    first, second = "Tracking breaks without warning.", "Setup eats a whole sprint."
    text = f"{first}\n{second}"
    assert cited_pages(_answer(text, _cite(text, first, A)), [first, second]) == [[CitedPage(A)], []]


def test_a_statement_of_several_sentences_gets_the_pages_of_each():
    statement = "Dashboards go unread. Nobody trusts the numbers."
    text = f"ROLE: {statement}\nPAIN: Something else."
    source = WebCitationSource(A, title="reddit.com", excerpts=["nobody trusts the numbers"])
    at = text.index("Nobody")
    quoted = Citation(sources=[source], anchor=ContentCitationAnchor(start=at, end=at + 26))
    # A page cited twice for one statement is listed once, as first named.
    messages = _answer(text, _cite(text, "Dashboards go unread.", A, B), quoted)
    assert cited_pages(messages, [statement]) == [[CitedPage(A, "", ()), CitedPage(B)]]
    assert cited_pages(_answer(text, quoted), [statement]) == [[CitedPage(A, "reddit.com", ("nobody trusts the numbers",))]]


def test_a_citation_that_only_brushes_a_line_is_not_about_it():
    first, second = "Tracking breaks without warning.", "Setup eats a whole sprint, every single time."
    text = f"{first}\n{second}"
    # Covers all of the second line and the last word of the first.
    messages = _answer(text, _cite(text, f"warning.\n{second}", A))
    assert cited_pages(messages, [first, second]) == [[], [CitedPage(A)]]


def test_a_stretch_that_runs_across_several_statements_is_about_none_of_them():
    # What Google returned for a JSON answer: every stretch starting at the same place and ending a statement later.
    # Counting those would hand the first statement every page of the answer.
    lines = ["Owns the roadmap.", "Tracking breaks without warning.", "Setup eats a sprint.", "Budgets are tight."]
    text = "\n".join(lines)
    growing = [
        Citation(sources=[WebCitationSource(url)], anchor=ContentCitationAnchor(start=0, end=text.index(line) + len(line)))
        for url, line in zip((A, B, C), lines[1:], strict=True)
    ]
    assert cited_pages(_answer(text, *growing), lines) == [[], [], [], []]


def test_a_statement_missing_from_the_answer_has_no_pages():
    text = "PAIN: Tracking breaks without warning."
    messages = _answer(text, _cite(text, "Tracking breaks without warning.", A))
    assert cited_pages(messages, ["Something the answer never said.", "", "   "]) == [[], [], []]


def test_citations_without_a_place_or_a_web_page_are_ignored():
    statement = "Tracking breaks without warning."
    unplaced = Citation(sources=[WebCitationSource(A)])
    document = Citation(
        sources=[DocumentCitationSource(title="upload.pdf")], anchor=ContentCitationAnchor(start=0, end=len(statement))
    )
    assert cited_pages(_answer(statement, unplaced, document), [statement]) == [[]]


def test_the_searches_are_those_the_provider_reports_each_once():
    messages: list[ModelMessage] = [
        ModelResponse(
            parts=[
                NativeToolCallPart(tool_name="web_search", args={"queries": ["pm analytics pain", "amplitude pricing"]}),
                NativeToolCallPart(tool_name="web_search", args={"query": "amplitude pricing"}),
                NativeToolCallPart(tool_name="web_fetch", args={"urls": ["https://a.example"]}),
                NativeToolCallPart(tool_name="web_search", args=None),
            ]
        )
    ]
    assert searches_of(messages) == ["pm analytics pain", "amplitude pricing"]


def test_the_pages_a_search_returned_are_listed_once_each_in_the_order_returned():
    results = [{"domain": "a.example", "title": "a.example", "uri": A}, {"domain": "b.example", "uri": B}]
    messages: list[ModelMessage] = [
        ModelResponse(
            parts=[
                NativeToolReturnPart(tool_name="web_search", content=results),
                NativeToolReturnPart(tool_name="web_search", content=[{"uri": A}, {"title": "no address"}, "junk"]),
                NativeToolReturnPart(tool_name="web_fetch", content=[{"uri": C}]),
                NativeToolReturnPart(tool_name="web_search", content="not a list"),
            ]
        )
    ]
    assert searched_pages(messages) == [CitedPage(A, "a.example"), CitedPage(B)]
