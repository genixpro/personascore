# pyright: strict
"""Retrieve bounded public evidence for persona research through Parallel's Search API."""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError

from personascore.general.backend.store.personas import Persona
from personascore.general.backend.store.projects import Project
from personascore.general.backend.web.links import public_page
from personascore.ontology.backend.enums import PurchaseContext, ResearchModule

SEARCH_URL = "https://api.parallel.ai/v1/search"
RESULTS_PER_SEARCH = 9
PAGES_PER_CATEGORY = 5
EXCERPTS_PER_PAGE = 2
EXCERPT_CHARS = 1600
SHARED_PLATFORMS = {"reddit.com", "linkedin.com", "medium.com", "substack.com", "youtube.com"}
TRACKING = {"fbclid", "gclid", "msclkid"}

BUYING_MODULES = {ResearchModule.triggers, ResearchModule.objections, ResearchModule.buying}


class ParallelSearchError(RuntimeError):
    """An evidence search failed before the writer could use its results."""


@dataclass(frozen=True)
class Search:
    """One request for a particular kind of persona evidence."""

    category: str
    objective: str
    queries: tuple[str, str]


@dataclass(frozen=True)
class Passage:
    """One excerpt and the retrieved page it came from."""

    id: str
    url: str
    title: str
    text: str
    categories: tuple[str, ...]
    published: str | None


@dataclass(frozen=True)
class EvidenceList:
    """Numbered excerpts and the searches that produced them."""

    passages: list[Passage]
    searches: list[str]

    def prompt(self) -> str:
        """Keep URLs out of the writer's inputs. Codes map back to the exact returned pages in code."""
        return json.dumps(
            [
                {
                    "id": passage.id,
                    "title": passage.title,
                    "text": passage.text,
                    "categories": passage.categories,
                    "published": passage.published,
                }
                for passage in self.passages
            ],
            ensure_ascii=False,
        )


def plan(persona: Persona, project: Project) -> list[Search]:
    """Choose retrieval categories for the requested sections and purchase context."""
    modules = set(persona.research_modules)
    consumer = persona.purchase_context == PurchaseContext.consumer
    role = persona.name[:100]
    segment = (persona.segment or "")[:100]
    category = (project.product.category or "")[:100]
    # Queries leave the workspace, so only the role, segment and public product category go into them.
    audience = " ".join(filter(None, (role, segment)))
    subject = " ".join(filter(None, (role, category)))
    scope = f" Audience: {audience}." + (f" Product category: {category}." if category else "")

    def search(label: str, objective: str, topic: str, first: str, second: str) -> Search:
        return Search(label, objective + scope, (f"{topic} {first}", f"{topic} {second}"))

    # Personal accounts and open discovery give even a narrowly selected report a place to find direct evidence.
    searches = [
        search(
            "practitioner write-ups" if not consumer else "shopper accounts",
            "Find attributed firsthand accounts describing a real workflow, difficulty, or decision.",
            subject,
            "personal blog experience",
            "firsthand case study",
        ),
        # Ask for posts and discussions from people describing their own work or purchases.
        search(
            "public discussions",
            "Find public social posts and forum discussions where someone in the audience describes their own experience.",
            subject,
            "forum experience tools tradeoffs",
            "public social post first-person experience",
        ),
        # Give evidence in formats outside the named categories a route into the candidate pool.
        search(
            "open discovery",
            "Find direct evidence from any public format. Prefer primary sources and concrete situations.",
            subject,
            "workflow examples",
            "practical field evidence",
        ),
        search(
            "independent interviews",
            "Find independent trade or consumer reporting that quotes people in this audience about actual decisions.",
            subject,
            "independent interview lessons",
            "trade press firsthand account",
        ),
        search(
            "operational case reports" if not consumer else "long-term use accounts",
            "Find specific cases about implementation, handoffs, day-to-day use and tradeoffs over time.",
            subject,
            "implementation workflow case study",
            "long term use lessons learned",
        ),
    ]
    # Buying accounts can explain specific choices and events that a role description cannot establish.
    if modules & BUYING_MODULES:
        searches.append(
            search(
                "interviews and buying decisions",
                "Find named people describing what prompted a purchase and how they compared real alternatives.",
                subject,
                "interview why chose",
                "purchase decision alternatives",
            )
        )
    # Job listings anchor professional responsibilities. Independent tests give buyers concrete comparisons.
    if not consumer:
        searches.append(
            search(
                "job descriptions",
                "Find employer-authored job descriptions for role responsibilities and tools.",
                role,
                "job description responsibilities",
                "careers tools responsibilities",
            )
        )
    elif modules & BUYING_MODULES:
        searches.append(
            search(
                "independent product tests",
                "Find independent comparisons with hands-on tests and a published method for evaluating options.",
                category or audience,
                "independent comparative tests methodology",
                "hands on testing buying tradeoffs",
            )
        )
    # Use population-level sources only for modules that need them.
    if ResearchModule.demographics in modules:
        searches.append(
            search(
                "government and official data",
                "Find primary public statistics with the measured population, dates, definitions and geography.",
                role,
                "government statistics demographics",
                "official population data",
            )
        )
    # Surveys can cover behavioral measures as well as demographics.
    if modules & {ResearchModule.demographics, ResearchModule.psychographics}:
        searches.append(
            search(
                "surveys and studies",
                "Find original studies with a stated methodology and sample matching the audience.",
                role,
                "survey respondents methodology",
                "study sample population",
            )
        )
    # Occupation profiles publish work styles that surveys often omit.
    if not consumer and ResearchModule.psychographics in modules:
        searches.append(
            search(
                "occupational profiles",
                "Find primary occupational profiles with published measures of work styles, values and interests.",
                role,
                "O*NET work styles ratings",
                "occupational work values interests profile",
            )
        )
    return searches


class Result(BaseModel):
    """Fields used from one Parallel result."""

    url: str = Field(description="Address of the source page.")
    title: str = Field(default="", description="Page title supplied by Parallel.")
    publish_date: str | None = Field(default=None, description="Publication date when reported.")
    excerpts: list[str] = Field(description="Text retrieved from the page.")


class Response(BaseModel):
    """Results returned by the Search endpoint."""

    results: list[Result] = Field(description="Pages and excerpts returned in search rank order.")


type PageKey = tuple[str, str, tuple[tuple[str, str], ...]]


def publisher_of(url: str) -> str:
    """Group ordinary subdomains for diversity and corroboration checks."""
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    labels = host.split(".")
    suffix_is_regional = len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in {"ac", "co", "com", "edu", "gov", "org"}
    return ".".join(labels[-(3 if suffix_is_regional else 2) :])


def _page_key(url: str) -> PageKey:
    parts = urlsplit(url)
    query = tuple(
        sorted(
            (key, value)
            for key, value in parse_qsl(parts.query, keep_blank_values=True)
            if key.casefold() not in TRACKING and not key.casefold().startswith("utm_")
        )
    )
    return ((parts.hostname or "").removeprefix("www."), parts.path.rstrip("/"), query)


@dataclass
class RankedEvidencePage:
    """A page with the excerpts and categories collected across search requests."""

    url: str
    title: str
    published: str | None
    categories: list[str] = field(default_factory=list[str])
    excerpts: list[str] = field(default_factory=list[str])


def _ranked_pages(searches: list[Search], responses: list[Response]) -> list[list[RankedEvidencePage]]:
    pages: dict[PageKey, RankedEvidencePage] = {}
    groups: list[list[RankedEvidencePage]] = []
    for search, response in zip(searches, responses, strict=True):
        group: dict[PageKey, RankedEvidencePage] = {}
        for result in response.results[:RESULTS_PER_SEARCH]:
            url = public_page(result.url)
            excerpts = [text.strip()[:EXCERPT_CHARS] for text in result.excerpts if text.strip()]
            if url is None or not excerpts:
                continue
            # Track every matching category but preserve only one copy of each excerpt.
            key = _page_key(url)
            page = pages.setdefault(key, RankedEvidencePage(url, result.title, result.publish_date))
            group[key] = page
            if search.category not in page.categories:
                page.categories.append(search.category)
            page.excerpts.extend(text for text in dict.fromkeys(excerpts) if text not in page.excerpts)
        groups.append(list(group.values()))
    return groups


def _select_pages(groups: list[list[RankedEvidencePage]]) -> list[RankedEvidencePage]:
    pages: dict[str, RankedEvidencePage] = {}
    category_counts: Counter[int] = Counter()
    publishers: Counter[str] = Counter()
    passages: set[str] = set()
    # Take one rank at a time across categories and leave room for less represented publishers.
    for rank in range(RESULTS_PER_SEARCH):
        for index, group in enumerate(groups):
            if rank >= len(group) or category_counts[index] >= PAGES_PER_CATEGORY:
                continue
            page = group[rank]
            host = publisher_of(page.url)
            # A mirrored excerpt counts once, even when it was found under different publisher domains.
            passage = re.sub(r"\W+", " ", page.excerpts[0].casefold()).strip()[:400]
            if page.url in pages or passage in passages or publishers[host] >= (4 if host in SHARED_PLATFORMS else 2):
                continue
            pages[page.url] = page
            category_counts[index] += 1
            publishers[host] += 1
            passages.add(passage)
    return list(pages.values())


def assemble(searches: list[Search], responses: list[Response]) -> EvidenceList:
    """Screen addresses, deduplicate pages and select excerpts across categories and publishers."""
    pages = _select_pages(_ranked_pages(searches, responses))
    # Assign IDs after deduplicating so two searches finding the same excerpt never make it look independent.
    passages = [
        Passage(f"E{index}", page.url, page.title[:240], excerpt, tuple(page.categories), page.published)
        for index, (page, excerpt) in enumerate(
            ((page, excerpt) for page in pages for excerpt in page.excerpts[:EXCERPTS_PER_PAGE]),
            start=1,
        )
    ]
    return EvidenceList(passages, [f"{search.category}: {', '.join(search.queries)}" for search in searches])


async def collect_evidence(persona: Persona, project: Project, api_key: str) -> EvidenceList:
    """Run independent searches together; incomplete provider requests never reach the writer."""
    searches = plan(persona, project)
    async with httpx.AsyncClient(timeout=35, follow_redirects=False) as client:

        async def retrieve(search: Search) -> Response:
            response = await client.post(
                SEARCH_URL,
                headers={"x-api-key": api_key},
                json={
                    "objective": search.objective,
                    "search_queries": list(search.queries),
                    "mode": "advanced",
                    "max_chars_total": 12000,
                    "advanced_settings": {"max_results": RESULTS_PER_SEARCH},
                },
            )
            response.raise_for_status()
            return Response.model_validate_json(response.content)

        try:
            responses = await asyncio.gather(*(retrieve(search) for search in searches), return_exceptions=True)
            return assemble(searches, _completed(responses))
        except (httpx.HTTPError, ValidationError):
            raise ParallelSearchError("Parallel Search could not supply the requested evidence.") from None


def _completed(results: list[Response | BaseException]) -> list[Response]:
    responses: list[Response] = []
    for result in results:
        if isinstance(result, BaseException):
            raise result
        responses.append(result)
    return responses
