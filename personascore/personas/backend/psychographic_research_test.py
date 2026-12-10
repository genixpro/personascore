"""Psychographic figures are kept only when the cited page states them, paired with their trait and scale."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from pydantic_ai.messages import NativeToolReturnPart

from personascore.ontology.backend.enums import ClaimKind, ResearchModule
from personascore.ontology.backend.psychographics import (
    PsychographicDimension,
    PsychographicMeasure,
    PsychographicObservation,
    PsychographicScale,
)
from personascore.personas.backend.grounding import CitedPage
from personascore.personas.backend.psychographic_research import (
    MAX_PER_DIMENSION,
    Candidate,
    candidates,
    select_observations,
    verified,
    verify_pages,
)
from personascore.personas.backend.research import QuickResearch, read_answer, write_up
from personascore.personas.backend.research_testing import LINK, PAGES, answer, locate, provider_response

PAGE = "https://www.onetonline.org/link/details/13-2011.00"
META = "Accountants and Auditors, United States, 2025"
SCALE = "Importance of each work style, rated from 0 to 100"
ROW = "92 Attention to Detail"
EVIDENCE = [f"{META}. Work Styles. {SCALE}. {ROW}. 88 Integrity. 70 Innovation."]


def rating(**changes: object) -> PsychographicMeasure:
    fields: dict[str, object] = {
        "dimension": "work_style",
        "trait": "Attention to Detail",
        "kind": "rating",
        "value": 92,
        "scale": {"low": 0, "high": 100},
        "population": "Accountants and Auditors",
        "geography": "United States",
        "year": 2025,
        "coverage": "target",
    }
    return PsychographicMeasure.model_validate({**fields, **changes})


def candidate(data: PsychographicMeasure | None = None, quotes: list[str] | None = None) -> Candidate:
    return Candidate(data=data or rating(), quotes=quotes or [META, SCALE, ROW])


@pytest.mark.unit
def test_a_rating_is_kept_when_the_page_pairs_the_trait_with_its_value_and_states_the_scale():
    assert verified(candidate(), EVIDENCE)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("data", "quotes"),
    [
        (rating(value=90), None),  # the page says 92
        (None, [META, SCALE, "92 Attention to Detail, the most important style"]),  # not on the page
        (None, [META, ROW]),  # the scale is the model's guess
        (None, [META, SCALE, "Attention to Detail", "88 Integrity"]),  # the value belongs to another trait
        (rating(geography="Canada"), None),  # another population
        (rating(year=2024), None),
    ],
)
def test_a_figure_the_page_does_not_state_is_dropped(data: PsychographicMeasure | None, quotes: list[str] | None):
    assert not verified(candidate(data, quotes), EVIDENCE)


@pytest.mark.unit
def test_an_occupation_row_on_a_page_about_the_trait_pairs_the_value_with_its_population():
    """As O*NET lists a work style: a page per trait, a short row per occupation, and no year on the page."""
    onet = rating(trait="Empathy", value=76, population="Registered Nurses", geography="U.S.", year=None)
    page = [
        (
            "Work Styles - Empathy by U.S. Department of Labor. Level. 100. means. Very beneficial. Level. 0. means. "
            "Little or no impact. 4, 29-1141.00, Registered Nurses Bright Outlook. 76. 3, 29-1171.00, Nurse Practitioners. 81."
        )
    ]
    quotes = [
        "Work Styles - Empathy by U.S. Department of Labor",
        "Level. 100. means",
        "Level. 0. means",
        "Registered Nurses Bright Outlook. 76.",
    ]
    assert verified(Candidate(data=onet, quotes=quotes), page)
    wrong_row = [*quotes[:3], "Nurse Practitioners. 81."]
    assert not verified(Candidate(data=onet.model_copy(update={"value": 81}), quotes=wrong_row), page)
    long_row = [*quotes[:3], page[0][page[0].index("Level. 0.") :]]
    assert not verified(Candidate(data=onet, quotes=long_row), page), "a long passage cannot pair a value by chance"


@pytest.mark.unit
def test_a_quote_matches_a_table_whatever_its_punctuation_and_spacing_but_not_another_number():
    """The provider's view of a page and the reader's text of it lay a table out differently; the words do not change."""
    page = [
        (
            "Accountants, United States. Importance rated from 0 to 100. Work Styles\n| Importance | Work Style |\n"
            "|    85    | Cautiousness  - A tendency to be careful | \n"
        )
    ]
    meta = "Accountants, United States. Importance rated from 0 to 100"
    data = rating(trait="Cautiousness", value=85, population="Accountants", geography="United States", year=None)
    assert verified(Candidate(data=data, quotes=[meta, "85. Cautiousness \N{EM DASH} A tendency to be careful"]), page)
    wrong = data.model_copy(update={"value": 86})
    assert not verified(Candidate(data=wrong, quotes=[meta, "86. Cautiousness - A tendency to be careful"]), page)


@pytest.mark.unit
def test_a_share_needs_a_percentage_beside_its_statement():
    share = rating(
        dimension="attitude", trait="trust the accuracy of AI tools", kind="share", value=41, scale=None, year=2025
    )
    meta = "Accountants and Auditors in the United States, 2025 survey"
    page = [f"{meta}: 41% trust the accuracy of AI tools; 30% distrust them."]
    assert verified(Candidate(data=share, quotes=[meta, "41% trust the accuracy of AI tools"]), page)
    bare = [f"{meta}: 41 trust the accuracy of AI tools."]
    assert not verified(Candidate(data=share, quotes=[meta, "41 trust the accuracy of AI tools"]), bare)


@pytest.mark.unit
def test_the_parser_keeps_valid_lines_and_ignores_broken_ones():
    good = json.dumps({"data": rating().model_dump(mode="json"), "quotes": [ROW]})
    broken = json.dumps({"data": {**rating().model_dump(mode="json"), "value": 400}, "quotes": [ROW]})
    assert [line for line, _ in candidates([good, "not json", broken])] == [good]


@pytest.mark.unit
def test_selection_keeps_one_figure_per_trait_preferring_the_target_population_then_the_newest():
    def observed(**changes: object) -> PsychographicObservation:
        return PsychographicObservation(data=rating(**changes), source_ids=["src_1"])

    broader = observed(coverage="broader", year=2026)
    old = observed(year=2020)
    new = observed(year=2024)
    other = observed(trait="Integrity", value=88)
    assert select_observations([broader, old, new, other]) == [new, other]

    many = [observed(trait=f"Style {n}", value=50) for n in range(MAX_PER_DIMENSION + 3)]
    assert len(select_observations(many)) == MAX_PER_DIMENSION


@pytest.mark.unit
async def test_an_unresolved_citation_never_triggers_a_page_read():
    async def read(url: str) -> str:
        raise AssertionError(url)

    assert await verify_pages([(candidate(), [CitedPage(PAGE)])], {PAGE: None}, read) == []


@pytest.mark.unit
def test_the_answer_s_psychographic_lines_are_read_under_their_own_labels():
    text = (
        "PSYCHOGRAPHIC: They trust peers over vendors. | confidence 4 | Many forum threads say so.\n"
        'PSYCHOGRAPHIC_DATA: {"data": {}, "quotes": ["a | confidence 3 | b"]}'
    )
    read = read_answer(text)
    assert read.psychographics == ["They trust peers over vendors."]
    assert read.psychographic_data == ['{"data": {}, "quotes": ["a | confidence 3 | b"]}']
    assert read.assessments["They trust peers over vendors."].level == 4


BLOG = f"{LINK}blog"
PEERS = "They trust a peer's recommendation over any vendor's claim."


def psychographic_answer(line: str) -> QuickResearch:
    return replace(answer(), psychographics=[PEERS], psychographic_data=[line])


@pytest.mark.unit
async def test_write_up_keeps_cited_findings_and_verified_figures_with_their_sources():
    line = json.dumps({"data": rating().model_dump(mode="json"), "quotes": [META, SCALE, ROW]})
    output = psychographic_answer(line)
    response = provider_response(output, {PEERS: [BLOG], line: [BLOG]}, excerpts={BLOG: EVIDENCE})

    async def read(url: str) -> str:
        raise AssertionError(f"the excerpt was enough, yet {url} was read")

    asked = [ResearchModule.role, ResearchModule.psychographics]
    found = await write_up(output, [response], research_modules=asked, locate=locate, read_evidence=read)

    assert [(c.kind, c.statement, c.source_ids) for c in found.claims] == [(ClaimKind.psychographic, PEERS, ["src_1"])]
    assert found.psychographics is not None
    (observation,) = found.psychographics
    assert observation.data.dimension == PsychographicDimension.work_style
    assert observation.data.scale == PsychographicScale(low=0, high=100)
    assert observation.source_ids == ["src_1"]
    assert [s.url for s in found.sources] == [PAGES[BLOG]]


@pytest.mark.unit
async def test_an_uncited_figure_is_checked_against_the_pages_the_provider_cited_elsewhere_in_the_run():
    """The provider often ties no citation to a JSON line; the run's other cited pages are still its own finds."""
    line = json.dumps({"data": rating().model_dump(mode="json"), "quotes": [META, SCALE, ROW]})
    output = psychographic_answer(line)
    response = provider_response(output, {PEERS: [BLOG]})
    opened: list[str] = []

    async def read(url: str) -> str:
        opened.append(url)
        return EVIDENCE[0]

    asked = [ResearchModule.role, ResearchModule.psychographics]
    found = await write_up(output, [response], research_modules=asked, locate=locate, read_evidence=read)
    assert found.psychographics is not None and [o.source_ids for o in found.psychographics] == [["src_1"]]
    assert opened == [PAGES[BLOG]]

    answered = provider_response(output, {})
    results = NativeToolReturnPart(tool_name="web_search", content=[{"uri": BLOG, "title": "a.example"}])
    searched = replace(answered, parts=[results, *answered.parts])
    opened.clear()
    found = await write_up(output, [searched], research_modules=asked, locate=locate, read_evidence=read)
    assert found.psychographics is not None and len(found.psychographics) == 1, "a page the search returned counts too"
    assert opened == [PAGES[BLOG]]

    alone = provider_response(output, {})
    nothing = await write_up(output, [alone], research_modules=asked, locate=locate, read_evidence=read)
    assert nothing.psychographics == [], "with no page from the provider there is nothing to check against"


@pytest.mark.unit
async def test_write_up_drops_unverified_figures_and_reads_nothing_for_a_section_not_asked_for():
    line = json.dumps({"data": rating(value=55).model_dump(mode="json"), "quotes": [META, SCALE, ROW]})
    output = psychographic_answer(line)
    response = provider_response(output, {line: [BLOG]}, excerpts={BLOG: EVIDENCE})

    async def read(url: str) -> str:
        return ""

    asked = [ResearchModule.role, ResearchModule.psychographics]
    found = await write_up(output, [response], research_modules=asked, locate=locate, read_evidence=read)
    assert found.psychographics == []
    assert [c.source_ids for c in found.claims] == [[]]

    elsewhere = await write_up(
        output, [response], research_modules=[ResearchModule.role, ResearchModule.pains], locate=locate, read_evidence=read
    )
    assert elsewhere.psychographics is None and elsewhere.claims == []
