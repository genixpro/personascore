"""Directory lifecycle over HTTP, including access through a shared link and importing its approved evidence."""

import pytest

from personascore.conftest import PROJECT_ID, USER_ID
from personascore.general.backend.api.client_testing import OTHER_USER, api_client
from personascore.general.backend.billing.billing_testing import research_quote_id
from personascore.general.backend.config import Settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.store_testing import SCOPE, claim, persona, research, source
from personascore.ontology.backend.enums import ClaimKind, ResearchModule

pytestmark = [pytest.mark.component, pytest.mark.record_store]

BASE = f"/api/projects/{PROJECT_ID}/personas"
SHARE = f"{BASE}/per_1/sharing"
DIR = "/api/persona-directory"


async def test_sharing_freezes_only_cited_evidence_and_revocation_preserves_imports(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await store.personas.insert(SCOPE, persona("per_1"))
    await store.research.insert(SCOPE, research(searches=["private search"]))
    async with api_client(store, monkeypatch) as c:
        preview = (await c.get(SHARE)).json()
        body = {"publisher": "Product team", "snapshot_version": preview["preview"]["snapshot_version"]}
        link = (await c.post(f"{SHARE}/link", json=body)).json()["share_token"]
        detail = (await c.get(f"{DIR}/{link}")).json()
        packet = detail["research"]
        assert packet["role_summary"] == ""
        assert [claim["id"] for claim in packet["claims"]] == ["claim_1"]
        assert packet["searches"] == []
        assert (await c.get(DIR)).json()["entries"] == []
        import_url = f"{BASE}/import/{link}?request_id=2362eae4-8807-49df-b017-66c914c519cd&snapshot_version={detail['snapshot_version']}"
        added = (await c.post(import_url)).json()
        assert (await c.post(import_url)).json()["id"] == added["id"]
        assert added["default_committee_weight"] == 2
        assert (await c.delete(f"{SHARE}/link")).status_code == 204
        assert (await c.get(f"{DIR}/{link}")).status_code == 404
        assert (await c.get(f"{BASE}/{added['id']}")).json()["research"]["claims"] == packet["claims"]


async def test_a_shared_persona_s_sections_travel_with_it_into_the_importing_project(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    asked = [ResearchModule.role, ResearchModule.tools]
    await store.personas.insert(SCOPE, persona("per_1", research_modules=asked))
    await store.research.insert(SCOPE, research(researched_modules=asked, claims=[claim(kind=ClaimKind.tool)]))
    async with api_client(store, monkeypatch) as c:
        preview = (await c.get(SHARE)).json()
        body = {"publisher": "Product team", "snapshot_version": preview["preview"]["snapshot_version"]}
        link = (await c.post(f"{SHARE}/link", json=body)).json()["share_token"]
        detail = (await c.get(f"{DIR}/{link}")).json()
        assert detail["research"]["researched_modules"] == ["role", "tools"]
        import_url = f"{BASE}/import/{link}?request_id=0b0e7c55-1a8e-4a43-9a51-7c5f3f6b1d2e&snapshot_version={detail['snapshot_version']}"
        added = (await c.post(import_url)).json()
        assert added["research_modules"] == ["role", "tools"]
        assert (await c.get(f"{BASE}/{added['id']}")).json()["research"]["researched_modules"] == ["role", "tools"]


async def test_structured_demographics_keep_their_sources_through_sharing_and_import(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    asked = [ResearchModule.role, ResearchModule.demographics]
    measure = {
        "data": {
            "metric": "employment_count",
            "population": "Analysts",
            "geography": "Canada",
            "start_year": 2025,
            "coverage": "broader",
            "kind": "statistic",
            "unit": "people",
            "statistic": "count",
            "value": 400,
        },
        "source_ids": ["src_2"],
    }
    await store.personas.insert(SCOPE, persona("per_1", research_modules=asked))
    await store.research.insert(
        SCOPE,
        research(
            researched_modules=asked,
            claims=[],
            demographics=[measure],
            sources=[source(), source("src_2", excerpts=["400 jobs"])],
        ),
    )

    async with api_client(store, monkeypatch) as c:
        preview = (await c.get(SHARE)).json()["preview"]
        body = {"publisher": "Product team", "snapshot_version": preview["snapshot_version"]}
        link = (await c.post(f"{SHARE}/link", json=body)).json()["share_token"]
        detail = (await c.get(f"{DIR}/{link}")).json()
        packet = detail["research"]
        assert packet["demographics"][0]["data"]["value"] == 400
        assert [item["id"] for item in packet["sources"]] == ["src_2"]
        assert "excerpts" not in packet["sources"][0]
        import_url = f"{BASE}/import/{link}?request_id=0b0e7c55-1a8e-4a43-9a51-7c5f3f6b1d2e&snapshot_version={detail['snapshot_version']}"
        added = (await c.post(import_url)).json()
        imported = (await c.get(f"{BASE}/{added['id']}")).json()["research"]
        assert imported["demographics"] == packet["demographics"]
        assert imported["sources"] == packet["sources"]


async def test_psychographic_figures_keep_their_sources_through_sharing_and_import(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    asked = [ResearchModule.role, ResearchModule.psychographics]
    figure = {
        "data": {
            "dimension": "work_value",
            "trait": "Independence",
            "kind": "rating",
            "value": 5.2,
            "scale": {"low": 1, "high": 7},
            "population": "Analysts",
            "geography": "United States",
            "year": 2025,
            "coverage": "target",
        },
        "source_ids": ["src_2"],
    }
    await store.personas.insert(SCOPE, persona("per_1", research_modules=asked))
    await store.research.insert(
        SCOPE,
        research(
            researched_modules=asked,
            claims=[claim(kind=ClaimKind.psychographic)],
            psychographics=[figure],
            sources=[source(), source("src_2", excerpts=["5.2 Independence"])],
        ),
    )

    async with api_client(store, monkeypatch) as c:
        preview = (await c.get(SHARE)).json()["preview"]
        body = {"publisher": "Product team", "snapshot_version": preview["snapshot_version"]}
        link = (await c.post(f"{SHARE}/link", json=body)).json()["share_token"]
        detail = (await c.get(f"{DIR}/{link}")).json()
        packet = detail["research"]
        assert packet["psychographics"][0]["data"]["trait"] == "Independence"
        assert [item["id"] for item in packet["sources"]] == ["src_1", "src_2"]
        import_url = f"{BASE}/import/{link}?request_id=5d7e2b1a-3c4f-4e6a-8b9c-0d1e2f3a4b5c&snapshot_version={detail['snapshot_version']}"
        added = (await c.post(import_url)).json()
        imported = (await c.get(f"{BASE}/{added['id']}")).json()["research"]
        assert imported["psychographics"] == packet["psychographics"]
        assert imported["claims"] == packet["claims"]


async def test_review_is_required_for_discovery(store: Store, project: Project, monkeypatch: pytest.MonkeyPatch):
    await store.personas.insert(SCOPE, persona("per_1"))
    await store.research.insert(SCOPE, research())
    async with api_client(store, monkeypatch, settings=Settings(directory_reviewer_user_ids=[USER_ID])) as c:
        preview = (await c.get(SHARE)).json()["preview"]
        await c.post(f"{SHARE}/submit", json={"publisher": "Community", "snapshot_version": preview["snapshot_version"]})
        assert (await c.get(DIR)).json()["entries"] == []
        (item,) = (await c.get(f"{DIR}/review")).json()
        assert (
            await c.post(
                f"{DIR}/review/{item['id']}", json={"decision": "approve", "snapshot_version": item["snapshot_version"]}
            )
        ).status_code == 204
        (listing,) = (await c.get(DIR)).json()["entries"]
        assert listing["name"] == preview["name"]
    async with api_client(store, monkeypatch, user=OTHER_USER) as c:
        assert (await c.get(f"{DIR}/{listing['id']}")).status_code == 200
        assert (await c.get(f"{DIR}/review")).status_code == 403
        for method, path in [
            ("GET", SHARE),
            ("DELETE", f"{SHARE}/link"),
            ("POST", f"{BASE}/import/{listing['id']}?request_id=2362eae4-8807-49df-b017-66c914c519cd&snapshot_version=x"),
        ]:
            assert (await c.request(method, path)).status_code == 404
        for action in ["link", "submit"]:
            assert (
                await c.post(f"{SHARE}/{action}", json={"publisher": "Other", "snapshot_version": "x"})
            ).status_code == 404


async def test_withdrawn_editorial_entries_stay_withdrawn_on_restart(store: Store, monkeypatch: pytest.MonkeyPatch):
    from personascore.personas.backend.editorial import seed_directory

    await seed_directory(store)
    async with api_client(store, monkeypatch, settings=Settings(directory_reviewer_user_ids=[USER_ID])) as c:
        entries = (await c.get(DIR)).json()["entries"]
        assert len({e["buying_role"] for e in entries}) == 3
        first = entries[0]
        assert (
            await c.post(
                f"{DIR}/review/{first['id']}", json={"decision": "withdraw", "snapshot_version": first["snapshot_version"]}
            )
        ).status_code == 204
        await seed_directory(store)
        assert (await c.get(f"{DIR}/{first['id']}")).status_code == 404


async def test_interrupted_import_can_resume_at_the_cap_without_duplicate_research(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    from unittest.mock import AsyncMock

    from personascore.personas.backend.editorial import seed_directory

    await seed_directory(store)
    async with api_client(store, monkeypatch, settings=Settings(max_personas_per_project=1)) as c:
        listing = (await c.get(DIR)).json()["entries"][0]
        url = f"{BASE}/import/{listing['id']}?request_id=2362eae4-8807-49df-b017-66c914c519cd&snapshot_version={listing['snapshot_version']}"
        with monkeypatch.context() as patch:
            patch.setattr(store.personas, "insert_once", AsyncMock(side_effect=ConnectionError))
            with pytest.raises(ConnectionError):
                await c.post(url)
        assert await store.personas.count(SCOPE) == 0
        assert (await c.post(url)).status_code == 201
        assert (await c.post(url)).status_code == 201
        assert (await c.post(url.replace("2362eae4", "1362eae4"))).status_code == 409
        assert await store.research.count(SCOPE) == 1
        assert await store.personas.count(SCOPE) == 1
        character = (await store.personas.list(SCOPE))[0].character
        assert character and character.model_dump() == listing["character"]
        assert await store.jobs.list(SCOPE) == []


async def test_rejecting_an_update_leaves_the_previous_listing_and_link_usable(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await store.personas.insert(SCOPE, persona("per_1"))
    await store.research.insert(SCOPE, research())
    async with api_client(store, monkeypatch, settings=Settings(directory_reviewer_user_ids=[USER_ID])) as c:
        snapshot_version = (await c.get(SHARE)).json()["preview"]["snapshot_version"]
        body = {"snapshot_version": snapshot_version, "publisher": "First edition"}
        link = (await c.post(f"{SHARE}/link", json=body)).json()["share_token"]
        await c.post(f"{SHARE}/submit", json=body)
        (item,) = (await c.get(f"{DIR}/review")).json()
        review = f"{DIR}/review/{item['id']}"
        await c.post(review, json={"decision": "approve", "snapshot_version": item["snapshot_version"]})
        await c.post(f"{SHARE}/submit", json={**body, "publisher": "Second edition"})
        assert (
            await c.post(review, json={"decision": "approve", "snapshot_version": item["snapshot_version"]})
        ).status_code == 409
        pending = next(v for v in (await c.get(f"{DIR}/review")).json() if v["status"] == "pending")
        await c.post(
            review,
            json={"decision": "decline", "snapshot_version": pending["snapshot_version"], "reason": "Clarify the audience."},
        )
        assert (await c.get(SHARE)).json()["reason"] == "Clarify the audience."
        assert (await c.get(f"{DIR}/{item['id']}")).json()["publisher"] == "First edition"
        await c.delete(f"{SHARE}/link")
        assert (await c.get(f"{DIR}/{link}")).status_code == 404
        assert (await c.get(f"{DIR}/{item['id']}")).status_code == 200


async def test_an_unlisted_recipient_can_import_across_organizations_without_source_access(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    art = {"first_name": "Jun", "portrait": "data:image/webp;base64,V0VCUA=="}
    await store.personas.insert(SCOPE, persona("per_1", character=art))
    await store.research.insert(SCOPE, research())
    async with api_client(store, monkeypatch) as publisher:
        preview = (await publisher.get(SHARE)).json()["preview"]
        link = (
            await publisher.post(
                f"{SHARE}/link", json={"publisher": "Team", "snapshot_version": preview["snapshot_version"]}
            )
        ).json()["share_token"]
    async with api_client(store, monkeypatch, user=OTHER_USER) as recipient:
        workspace = (await recipient.get("/api/me")).json()["workspaces"][0]["id"]
        project_id = (await recipient.post(f"/api/workspaces/{workspace}/projects", json={"name": "Receiver"})).json()["id"]
        detail = (await recipient.get(f"{DIR}/{link}")).json()
        assert (await recipient.get(SHARE)).status_code == 404
        base = f"/api/projects/{project_id}/personas"
        url = f"{base}/import/{link}?request_id=2362eae4-8807-49df-b017-66c914c519cd&snapshot_version={detail['snapshot_version']}"
        # A persona already in the project takes the first colour, so the copy takes the next.
        draft = "0b6f5a1e-3c2d-4e8f-9a7b-1c2d3e4f5a6b"
        quote = await research_quote_id(recipient, project_id, authoring_request_id=draft)
        existing = {
            "request_id": draft,
            "research_modules": ["role", "pains"],
            "quote_id": quote,
            "name": "Existing panel member",
        }
        assert (await recipient.post(f"{base}/wizard", json=existing)).status_code == 201
        copied = (await recipient.post(url)).json()
        assert copied["character"] == art and copied["character_job"] is None
        assert copied["persona_color"] == "teal"
        assert (await recipient.post(url)).json()["persona_color"] == "teal"
        assert copied["project_id"] == project_id
        assert copied["research_job"] is None
        packet = (await recipient.get(f"{base}/{copied['id']}")).json()["research"]
        assert packet["created_at"] == detail["researched_at"]
        assert packet["sources"] == detail["research"]["sources"]


async def test_signed_out_directory_requests_require_authentication(store: Store):
    import httpx

    from personascore.general.backend.api.app import create_app
    from personascore.general.backend.config import get_settings
    from personascore.general.backend.tenancy.auth import get_store

    app = create_app()
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_settings] = lambda: Settings(auth_dev_user=None)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for path in [DIR, f"{DIR}/link_missing", f"{DIR}/review", SHARE]:
            assert (await client.get(path)).status_code == 401


async def test_a_persona_added_from_a_listing_names_that_listing_and_one_from_a_link_names_none(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """The Personas screen marks a listing "In project" by this id. A link's key is a capability and is never kept."""
    from personascore.personas.backend.editorial import seed_directory

    await seed_directory(store)
    await store.personas.insert(SCOPE, persona("per_1"))
    await store.research.insert(SCOPE, research())
    async with api_client(store, monkeypatch) as c:
        listing = (await c.get(DIR)).json()["entries"][0]
        url = f"{BASE}/import/{listing['id']}?request_id=2362eae4-8807-49df-b017-66c914c519cd&snapshot_version={listing['snapshot_version']}"
        added = (await c.post(url)).json()
        assert added["copied_from_listing_id"] == listing["id"], "a copy from a listing must say which listing it came from"
        listed = {p["id"]: p for p in (await c.get(BASE)).json()}
        assert listed[added["id"]]["copied_from_listing_id"] == listing["id"], "the roster carries the listing id too"
        assert listed["per_1"]["copied_from_listing_id"] is None, "a persona made in the project came from no listing"

        snapshot_version = (await c.get(SHARE)).json()["preview"]["snapshot_version"]
        link = (await c.post(f"{SHARE}/link", json={"publisher": "Team", "snapshot_version": snapshot_version})).json()[
            "share_token"
        ]
        detail = (await c.get(f"{DIR}/{link}")).json()
        url = f"{BASE}/import/{link}?request_id=3362eae4-8807-49df-b017-66c914c519cd&snapshot_version={detail['snapshot_version']}"
        assert (await c.post(url)).json()["copied_from_listing_id"] is None, "an unlisted link's key must not be stored"
