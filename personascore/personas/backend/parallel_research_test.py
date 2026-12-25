"""Offline checks for Parallel search requests and their returned evidence."""

import json

import httpx
import pytest

from personascore.general.backend.store.projects import Product, Project
from personascore.general.backend.store.store_testing import SCOPE, persona
from personascore.ontology.backend.enums import PurchaseContext, ResearchModule
from personascore.personas.backend import parallel_research
from personascore.personas.backend.parallel_research import (
    ParallelSearchError,
    Response,
    Result,
    Search,
    assemble,
    collect_evidence,
    plan,
)


def _project() -> Project:
    return Project(
        id=SCOPE.project_id,
        workspace_id=SCOPE.workspace_id,
        name="Private project",
        product=Product(
            category="product analytics",
            description="Private product description",
            url="https://private-product.example/",
        ),
        created_by="test-user",
    )


@pytest.mark.unit
def test_searches_follow_the_audience_and_selected_modules():
    professional = persona(
        research_modules=[
            ResearchModule.role,
            ResearchModule.buying,
            ResearchModule.demographics,
            ResearchModule.psychographics,
        ],
    )
    searches = plan(professional, _project())
    assert {search.category for search in searches} == {
        "practitioner write-ups",
        "public discussions",
        "open discovery",
        "independent interviews",
        "operational case reports",
        "interviews and buying decisions",
        "job descriptions",
        "government and official data",
        "surveys and studies",
        "occupational profiles",
    }
    buyer = persona(name="First-time stroller buyer", purchase_context=PurchaseContext.consumer)
    assert {search.category for search in plan(buyer, _project())} == {
        "shopper accounts",
        "public discussions",
        "open discovery",
        "independent interviews",
        "long-term use accounts",
        "interviews and buying decisions",
        "independent product tests",
    }


@pytest.mark.unit
@pytest.mark.parametrize("failing", [False, True])
async def test_parallel_requests_use_public_brief_and_return_deduplicated_excerpts(monkeypatch, failing: bool):
    requests = []
    real_client = httpx.AsyncClient

    def respond(request: httpx.Request) -> httpx.Response:
        data = json.loads(request.content)
        requests.append(data)
        assert str(request.url) == "https://api.parallel.ai/v1/search"
        assert request.headers["x-api-key"] == "offline-key"
        assert data["advanced_settings"]["max_results"] == 9
        assert len(data["search_queries"]) == 2
        assert "Head of Product" in request.content.decode()
        assert "private" not in request.content.decode().lower()
        if failing and "employer-authored" in data["objective"]:
            return httpx.Response(503)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": f"https://research.example/report?utm_source=result{len(requests)}",
                        "title": "Research report",
                        "publish_date": "2026-07-14",
                        "excerpts": ["What we observed.", "What we tried."],
                    },
                    {"url": "https://127.0.0.1/note", "excerpts": ["private page"]},
                    {"url": "https://research.example/empty", "excerpts": []},
                ]
            },
        )

    monkeypatch.setattr(
        parallel_research.httpx,
        "AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(respond), **kwargs),
    )
    if failing:
        with pytest.raises(ParallelSearchError, match="could not supply"):
            await collect_evidence(persona(), _project(), "offline-key")
        return
    evidence = await collect_evidence(persona(), _project(), "offline-key")
    assert len(requests) == len(evidence.searches) == 7
    assert [(passage.id, passage.text) for passage in evidence.passages] == [
        ("E1", "What we observed."),
        ("E2", "What we tried."),
    ]
    assert all(len(passage.categories) == len(requests) for passage in evidence.passages)
    assert evidence.passages[0].published == "2026-07-14"
    assert "research.example" not in evidence.prompt()


@pytest.mark.unit
def test_a_large_search_keeps_room_for_other_publishers_and_evidence_categories():
    searches = [Search("interviews", "", ("a", "b")), Search("surveys", "", ("c", "d"))]
    interviews = [
        Result(url=f"https://blog.research.example/interview/{n}", excerpts=[f"Interview number {n}."]) for n in range(5)
    ]
    interviews += [
        Result(url=f"https://source{n}.example/report", excerpts=[f"Company report number {n}."]) for n in range(5)
    ]
    survey = Result(url="https://independent.example/survey", excerpts=["Reported independent survey results."])
    pool = assemble(searches, [Response(results=interviews), Response(results=[survey])])
    assert [p.url for p in pool.passages] == [
        interviews[0].url,
        survey.url,
        interviews[1].url,
        interviews[5].url,
        interviews[6].url,
        interviews[7].url,
    ]
