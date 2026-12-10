"""Customer contract checks exercise the real key boundary and the public schema."""

import pytest

from personascore.conftest import PROJECT_ID, WORKSPACE_ID
from personascore.general.backend.api.client_testing import api_client
from personascore.general.backend.config import Settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project

pytestmark = [pytest.mark.component, pytest.mark.record_store]


async def test_revoking_a_project_key_ends_access(store: Store, project: Project, monkeypatch: pytest.MonkeyPatch):
    """A secret works only for its project and only while its owner keeps it active."""
    inventory = f"/api/workspaces/{WORKSPACE_ID}/api-keys"
    resource = f"/api/v1/projects/{PROJECT_ID}"
    async with api_client(store, monkeypatch) as client:
        issued = await client.post(inventory, json={"name": "CI", "project_id": PROJECT_ID})
        assert issued.status_code == 201, issued.text
        token = issued.json()["secret"]
        headers = {"Authorization": f"Bearer {token}"}
        assert token not in (await client.get(inventory)).text
        assert (await client.get(resource, headers=headers)).status_code == 200
        assert (await client.get(resource)).status_code == 401
        assert (await client.get("/api/v1/projects/proj_other", headers=headers)).status_code == 404
        assert (await client.delete(f"{inventory}/{issued.json()['key']['id']}")).status_code == 204
        assert (await client.get(resource, headers=headers)).status_code == 401


async def test_simultaneous_scoring_retries_start_and_charge_once(store, project, queue, monkeypatch):
    """One client intent owns one run even if the network loses its first response."""
    from asyncio import gather
    from uuid import uuid4

    from personascore.general.backend.store.store_testing import SCOPE, scorecard

    await store.scorecards.insert(SCOPE, scorecard("card_ci"))
    async with api_client(store, monkeypatch) as client:
        token = (
            await client.post(
                f"/api/workspaces/{WORKSPACE_ID}/api-keys",
                json={"name": "CI", "project_id": PROJECT_ID, "grants": ["read", "run"]},
            )
        ).json()["secret"]
        auth = {"Authorization": f"Bearer {token}"}
        headers = {**auth, "Idempotency-Key": str(uuid4())}
        path = f"/api/v1/projects/{PROJECT_ID}"
        listed = await client.get(path + "/runnable-scorecard-revisions", headers=auth)
        body = {
            "scoring_input": {"kind": "web", "url": "https://example.com"},
            "scorecard_revision_ids": [listed.json()[0]["scorecard_revision_id"]],
        }
        quote = await client.post(
            path + "/quotes",
            headers={**auth, "Idempotency-Key": str(uuid4())},
            json={
                "pricing_target": {"kind": "score_run", "scoring_input": body["scoring_input"]},
                "scorecard_revision_ids": body["scorecard_revision_ids"],
            },
        )
        assert quote.status_code == 201, quote.text
        body["quote_id"] = quote.json()["id"]

        async def submit():
            return await client.post(path + "/score-runs", headers=headers, json=body)

        first, second = await gather(submit(), submit())
        assert 201 in (first.status_code, second.status_code)
        replay = await submit()
        assert replay.status_code == 201, replay.text
        assert len(queue.tasks) == 1
        assert (await client.get(replay.headers["Location"], headers=auth)).json()["state"] == "queued"
        assert (await client.get(path + "/score-runs", headers=auth)).json()["items"] == [replay.json()]
        assert (
            await client.post(
                path + "/score-runs",
                headers=headers,
                json=body | {"scoring_input": {"kind": "web", "url": "https://different.example"}},
            )
        ).status_code == 409
        ledger = await store.wallet.history(project.scope.workspace)
        assert len([e for e in ledger if e.kind == "reserve"]) == 1


async def test_replacement_remains_active_after_old_key_is_revoked(store, project, monkeypatch):
    """Rotation permits overlap while preserving the project restriction and grants."""
    path = f"/api/workspaces/{WORKSPACE_ID}/api-keys"
    async with api_client(store, monkeypatch) as client:
        old = (await client.post(path, json={"name": "CI", "project_id": PROJECT_ID})).json()
        old_id = old["key"]["id"]
        replacement = (await client.post(f"{path}/{old_id}/rotate")).json()
        assert replacement["key"]["replaces"] == old_id
        assert replacement["key"]["grants"] == ["read"]
        await client.delete(f"{path}/{old_id}")
        read = await client.get(
            f"/api/v1/projects/{PROJECT_ID}", headers={"Authorization": "Bearer " + replacement["secret"]}
        )
        assert read.status_code == 200


async def test_workspace_keys_share_a_request_limit(store, project, monkeypatch):
    """Issuing a second credential cannot reset a workspace's rate limit."""
    settings = Settings(public_api_requests_per_minute=1)
    async with api_client(store, monkeypatch, settings=settings) as client:
        for expected in (200, 429):
            key = (
                await client.post(f"/api/workspaces/{WORKSPACE_ID}/api-keys", json={"name": "CI", "project_id": PROJECT_ID})
            ).json()
            result = await client.get(f"/api/v1/projects/{PROJECT_ID}", headers={"Authorization": "Bearer " + key["secret"]})
            assert result.status_code == expected, result.text
        assert int(result.headers["Retry-After"]) > 0


async def test_service_keys_cannot_access_other_tenants_on_any_public_route(store, project, monkeypatch):
    """Every operation checks the target workspace even with all four permissions."""
    from uuid import uuid4

    from personascore.general.backend.api.developers import schema

    async with api_client(store, monkeypatch) as client:
        key = (
            await client.post(
                f"/api/workspaces/{WORKSPACE_ID}/api-keys",
                json={"name": "CI", "workspace_wide": True, "grants": ["read", "run", "write", "create_projects"]},
            )
        ).json()
        for path, methods in schema()["paths"].items():
            foreign = path.format(
                workspace_slug="workspace-elsewhere",
                project_id="proj_elsewhere",
                persona_id="per_elsewhere",
                run_id="run_elsewhere",
                job_id="job_elsewhere",
                evidence_id="evd_elsewhere",
                document_id="doc_aaaaaaaaaaaaaaaa",
            )
            for method in methods:
                result = await client.request(
                    method.upper(),
                    foreign,
                    json={},
                    headers={"Authorization": "Bearer " + key["secret"], "Idempotency-Key": str(uuid4())},
                )
                assert result.status_code == 404, (method, foreign, result.text)


async def test_nonmember_cannot_manage_another_workspaces_keys(store, project, monkeypatch):
    """Inventory, issuance, replacement and revocation all require owner membership."""
    from personascore.general.backend.api.client_testing import OTHER_USER

    base = f"/api/workspaces/{WORKSPACE_ID}/api-keys"
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        for method, path in [("GET", base), ("POST", base), ("POST", base + "/key_1/rotate"), ("DELETE", base + "/key_1")]:
            result = await client.request(method, path, json={"name": "test", "project_id": PROJECT_ID})
            assert result.status_code == 404


async def test_workspace_integration_can_prepare_a_project_and_research_before_scoring(
    store, workspace, queue, files, monkeypatch
):
    """One customer integration follows job links and gets grounded findings and graded evidence."""
    from uuid import uuid4

    from personascore.general.backend.store.references import target
    from personascore.general.backend.store.store_testing import scorecard
    from personascore.ontology.backend.enums import CardTemplate
    from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
    from personascore.ontology.backend.sids import SidKind
    from personascore.personas.backend import research
    from personascore.personas.backend.research_testing import LINK, answer, locate, provider_response, researching
    from personascore.scorecards.backend import runs
    from personascore.scorecards.backend.grading import Finding
    from personascore.scorecards.backend.grading_testing import replying_with_findings
    from personascore.scorecards.backend.templates import template_criteria
    from personascore.sites.backend.capture_testing import FakeCapturer

    settings = Settings()
    async with api_client(store, monkeypatch, settings=settings, files=files) as client:
        key = (
            await client.post(
                f"/api/workspaces/{WORKSPACE_ID}/api-keys",
                json={"name": "CI", "workspace_wide": True, "grants": ["read", "run", "write", "create_projects"]},
            )
        ).json()
        auth = {"Authorization": "Bearer " + key["secret"]}

        async def post(path, body=None):
            response = await client.post(path, json=body, headers={**auth, "Idempotency-Key": str(uuid4())})
            assert response.status_code == 201, response.text
            return response.json()

        collection = "/api/v1/workspaces/test-workspace/projects"
        project = await post(
            collection,
            {"name": "Release review", "product": {"url": "https://example.com", "description": "Browser tools."}},
        )
        assert (await client.get(collection, headers=auth)).json()["items"] == [project]
        internal_project = await target(store, WorkspaceScope(WORKSPACE_ID), SidKind.project, project["id"])
        assert internal_project is not None
        scope = ProjectScope(WORKSPACE_ID, internal_project)
        path = "/api/v1/projects/" + project["id"]
        brief = (await client.get(path + "/product", headers=auth)).json()["product"]
        assert (await client.put(path + "/product", headers=auth, json={"product": brief})).status_code == 200
        assert (await post(path + "/product/analysis", {"url": "https://example.com"}))["state"] == "queued"
        assert (await post(path + "/personas/suggestions"))["state"] == "queued"
        assert (await client.get(path + "/personas/suggestions", headers=auth)).status_code == 200
        persona = await post(path + "/personas", {"name": "Head of Product"})
        person = path + "/personas/" + persona["id"]
        missing_quote = await client.post(person + "/research", headers={**auth, "Idempotency-Key": str(uuid4())})
        assert missing_quote.status_code == 409
        assert "quote" in missing_quote.json()["detail"]
        # Each piece of work is quoted first and its quote approved by passing its id.
        research_quote = await post(
            path + "/quotes", {"pricing_target": {"kind": "persona_research", "persona_id": persona["id"]}}
        )
        job = await post(person + f"/research?quote_id={research_quote['id']}")
        pain = "Teams lose track of competing launches."
        llm, _ = researching(provider_response(answer(pains=[pain]), {pain: [LINK + "thread"]}), store)
        internal_job = await target(store, scope, SidKind.job, job["id"])
        assert internal_job is not None
        await research.execute_research(research.Workbench(store, llm, settings, locate), scope, internal_job)
        assert pain in (await client.get(person, headers=auth)).text
        card = await store.scorecards.insert(
            scope,
            scorecard(
                "card_ci",
                workspace_id=scope.workspace_id,
                project_id=scope.project_id,
                criteria=template_criteria(CardTemplate.first_impression),
            ),
        )
        listed = await client.get(path + "/runnable-scorecard-revisions", headers=auth)
        assert listed.status_code == 200
        (choice,) = listed.json()
        assert choice["scorecard_revision_id"].startswith("scorecard:") and choice["scorecard_revision_id"].endswith("@1")
        assert (choice["name"], choice["revision_number"]) == (card.name, card.revision_number)
        selection = {"scorecard_revision_ids": [choice["scorecard_revision_id"]]}
        score_quote = await post(
            path + "/quotes",
            {
                "pricing_target": {"kind": "score_run", "scoring_input": {"kind": "web", "url": "https://example.com"}},
                **selection,
            },
        )
        run = await post(
            path + "/score-runs",
            {"scoring_input": {"kind": "web", "url": "https://example.com"}, "quote_id": score_quote["id"], **selection},
        )
        findings = [
            Finding(criterion=c.id, score=72, page=1, evidence="Product screenshot.", improvement="Add a caption.")
            for c in template_criteria(CardTemplate.first_impression)
        ]
        grader = replying_with_findings(findings, store=store)
        internal_run = await target(store, scope, SidKind.run, run["id"])
        assert internal_run is not None
        await runs.execute_run(
            runs.Workbench(store, files, grader, FakeCapturer(), settings),
            scope,
            internal_run,
        )
        result = (await client.get(path + "/score-runs/" + run["id"], headers=auth)).json()
        assert result["evaluation_summaries"][0]["score"] == 72
        assert (
            await client.get(path + "/scoring-evidence/" + result["evidence"]["id"] + "/pdf", headers=auth)
        ).status_code == 200
        assert (await client.delete(person, headers=auth)).status_code == 204


async def test_keys_require_a_valid_owner_selected_scope(store, project, monkeypatch):
    """An empty scope never silently issues a workspace credential."""
    base = f"/api/workspaces/{WORKSPACE_ID}/api-keys"
    async with api_client(store, monkeypatch) as client:
        for body in (
            {"name": "CI"},
            {"name": "CI", "project_id": PROJECT_ID, "workspace_wide": True},
            {"name": "CI", "project_id": PROJECT_ID, "grants": ["create_projects"]},
        ):
            assert (await client.post(base, json=body)).status_code == 422
        assert (await client.post(base, json={"name": "CI", "project_id": "proj_missing"})).status_code == 404


async def test_expired_keys_cannot_authenticate_or_issue_a_replacement(store, project, monkeypatch):
    """Both service authentication and rotation evaluate expiry at the time of use."""
    from datetime import timedelta

    from personascore.general.backend.store import api_keys

    base = f"/api/workspaces/{WORKSPACE_ID}/api-keys"
    async with api_client(store, monkeypatch) as client:
        key = (await client.post(base, json={"name": "CI", "project_id": PROJECT_ID, "expires_in_days": 1})).json()
        later = api_keys.now() + timedelta(days=2)
        monkeypatch.setattr(api_keys, "now", lambda: later)
        assert (
            await client.get(f"/api/v1/projects/{PROJECT_ID}", headers={"Authorization": "Bearer " + key["secret"]})
        ).status_code == 401
        assert (await client.post(f"{base}/{key['key']['id']}/rotate")).status_code == 404


async def test_developer_reference_describes_only_customer_operations(store, monkeypatch):
    """Public resources need no key and all documented operations have a browsable reference."""
    async with api_client(store, monkeypatch) as client:
        spec = (await client.get("/api/v1/openapi.json")).json()
        reference = await client.get("/developers/reference")
        assert reference.status_code == 200
        for path, commands in spec["paths"].items():
            assert path.startswith("/api/v1/")
            for operation in commands.values():
                assert f'id="{operation["operationId"]}"' in reference.text
        assert "api-keys" not in spec["paths"]
        assert (await client.get("/developers")).status_code == 200
        assert "--ps-font-sans" in (await client.get("/developers/style.css")).text


async def test_read_grant_is_limited_to_its_project_even_inside_the_workspace(store, project, monkeypatch):
    """A project credential cannot edit data, spend credits or read a sibling project."""
    from uuid import uuid4

    async with api_client(store, monkeypatch) as client:
        sibling = (await client.post(f"/api/workspaces/{WORKSPACE_ID}/projects", json={"name": "Sibling"})).json()["id"]
        base = f"/api/workspaces/{WORKSPACE_ID}/api-keys"
        key = (await client.post(base, json={"name": "Reader", "project_id": PROJECT_ID})).json()
        headers = {"Authorization": "Bearer " + key["secret"], "Idempotency-Key": str(uuid4())}
        path = f"/api/v1/projects/{PROJECT_ID}"
        for suffix, body in [
            ("/personas", {"name": "Buyer"}),
            ("/score-runs", {"scorecard_revision_ids": ["scorecard:unknown@1"]}),
        ]:
            denied = await client.post(path + suffix, json=body, headers=headers)
            assert denied.status_code == 403
            assert denied.json()["code"] == "permission_denied"
        assert (await client.get("/api/v1/projects/" + sibling, headers=headers)).status_code == 404
        assert (await client.get(f"/api/v1/workspaces/{WORKSPACE_ID}/projects", headers=headers)).status_code == 404


async def test_cursor_pages_skip_an_already_returned_record(store, project, monkeypatch):
    """Removing the last record of a page does not invalidate its cursor."""
    from personascore.general.backend.store.store_testing import SCOPE, persona

    for ident in ("per_a", "per_b", "per_c"):
        await store.personas.insert(SCOPE, persona(ident, name=ident))
    async with api_client(store, monkeypatch) as client:
        key = (
            await client.post(f"/api/workspaces/{WORKSPACE_ID}/api-keys", json={"name": "Reader", "project_id": PROJECT_ID})
        ).json()
        headers = {"Authorization": "Bearer " + key["secret"]}
        path = f"/api/v1/projects/{PROJECT_ID}/personas"
        first = (await client.get(path, params={"limit": 2}, headers=headers)).json()
        assert [p["id"] for p in first["items"]] == ["persona:per-a", "persona:per-b"]
        assert first["next_cursor"] == "persona:per-b"
        await store.personas.delete(SCOPE, "per_b")
        last = (await client.get(path, params={"cursor": first["next_cursor"]}, headers=headers)).json()
        assert [p["id"] for p in last["items"]] == ["persona:per-c"]
        assert "workspace_id" not in first["items"][0]
        assert last["next_cursor"] is None


async def test_public_project_creation_honors_the_shared_project_cap(store, workspace, monkeypatch):
    """A workspace integration receives the existing cap conflict even if each request has a fresh ID."""
    from uuid import uuid4

    settings = Settings(max_projects_per_workspace=1)
    async with api_client(store, monkeypatch, settings=settings) as client:
        await client.post(f"/api/workspaces/{WORKSPACE_ID}/projects", json={"name": "Existing"})
        key = (
            await client.post(
                f"/api/workspaces/{WORKSPACE_ID}/api-keys",
                json={"name": "Builder", "workspace_wide": True, "grants": ["create_projects"]},
            )
        ).json()
        url = "/api/v1/workspaces/test-workspace/projects"
        headers = {"Authorization": "Bearer " + key["secret"], "Idempotency-Key": str(uuid4())}
        for _ in range(2):
            response = await client.post(url, json={"name": "Second"}, headers=headers)
            assert response.status_code == 409
            assert "project limit" in response.json()["detail"]


async def test_public_persona_creation_honors_the_project_s_persona_cap(store, project, monkeypatch):
    """A key cannot add personas past the cap the app enforces; the refusal says why."""
    from uuid import uuid4

    async with api_client(store, monkeypatch, settings=Settings(max_personas_per_project=0)) as client:
        key = (
            await client.post(
                f"/api/workspaces/{WORKSPACE_ID}/api-keys",
                json={"name": "Writer", "project_id": PROJECT_ID, "grants": ["write"]},
            )
        ).json()
        response = await client.post(
            f"/api/v1/projects/{PROJECT_ID}/personas",
            json={"name": "Buyer"},
            headers={"Authorization": "Bearer " + key["secret"], "Idempotency-Key": str(uuid4())},
        )
    assert response.status_code == 409, response.text
    assert "0 personas, the most it can hold" in response.json()["detail"]
    assert await store.personas.count(project.scope) == 0


async def test_creating_a_persona_with_write_permission_never_starts_model_work(store, project, queue, monkeypatch):
    """A customer's data-only key can create a persona without authorizing portrait generation."""
    from uuid import uuid4

    async with api_client(store, monkeypatch) as client:
        key = (
            await client.post(
                f"/api/workspaces/{WORKSPACE_ID}/api-keys",
                json={"name": "Writer", "project_id": PROJECT_ID, "grants": ["write"]},
            )
        ).json()
        response = await client.post(
            f"/api/v1/projects/{PROJECT_ID}/personas",
            json={"name": "Buyer"},
            headers={"Authorization": "Bearer " + key["secret"], "Idempotency-Key": str(uuid4())},
        )
        assert response.status_code == 201, response.text
        assert queue.tasks == []


async def test_workspace_members_need_ownership_to_manage_keys(store, workspace, monkeypatch):
    """Being in the workspace is sufficient for other screens but cannot authorize key administration."""
    from personascore.general.backend.api.client_testing import OTHER_USER
    from personascore.ontology.backend.enums import MemberRole

    await store.memberships.add(WORKSPACE_ID, OTHER_USER.user_id, MemberRole.member)
    base = f"/api/workspaces/{WORKSPACE_ID}/api-keys"
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        for method, path in [
            ("GET", base),
            ("POST", base),
            ("DELETE", base + "/key_sample"),
            ("POST", base + "/key_sample/rotate"),
        ]:
            result = await client.request(method, path, json={"name": "CI", "workspace_wide": True})
            assert result.status_code == 403


async def test_workspace_project_cursor_accepts_a_returned_slug(store, project, monkeypatch):
    """The public workspace picker can continue a page without a database identifier."""
    async with api_client(store, monkeypatch) as client:
        sibling = await client.post(f"/api/workspaces/{WORKSPACE_ID}/projects", json={"name": "Also a project"})
        assert sibling.status_code == 201
        key = (
            await client.post(f"/api/workspaces/{WORKSPACE_ID}/api-keys", json={"name": "Read", "workspace_wide": True})
        ).json()
        headers = {"Authorization": "Bearer " + key["secret"]}
        path = "/api/v1/workspaces/test-workspace/projects"
        request = await client.get(path, headers=headers, params={"limit": 1})
        assert request.status_code == 200, request.text
        first = request.json()
        last = (await client.get(path, headers=headers, params={"cursor": first["next_cursor"]})).json()
        assert {page["items"][0]["id"] for page in (first, last)} == {"acme-onboarding", "also-a-project"}
        assert {page["items"][0]["workspace_slug"] for page in (first, last)} == {"test-workspace"}
        assert "workspace_id" not in first["items"][0]
        assert last["next_cursor"] is None
        assert (await client.get(path, headers=headers, params={"cursor": "missing-project"})).status_code == 422


async def test_read_key_retrieves_a_runs_first_page_without_the_full_pdf(store, files, project, monkeypatch):
    from personascore.general.backend.store.store_testing import SCOPE, capture, score_run

    await store.scoring_evidence.insert(SCOPE, capture("evd_retained", cover_path="private/cover"))
    await store.score_runs.insert(SCOPE, score_run("run_retained", evidence_id="evd_retained"))
    await files.put_bytes("private/cover", b"first page")
    async with api_client(store, monkeypatch, files=files) as client:
        key = (
            await client.post(f"/api/workspaces/{WORKSPACE_ID}/api-keys", json={"name": "history", "project_id": PROJECT_ID})
        ).json()["secret"]
        path = f"/api/v1/projects/{project.id}/score-runs/run_retained/cover"
        response = await client.get(path, headers={"Authorization": "Bearer " + key})
        assert response.status_code == 200 and response.content == b"first page"
        assert response.headers["content-type"] == "image/webp"
        unavailable = path.replace("run_retained", "run_missing")
        assert (await client.get(unavailable, headers={"Authorization": "Bearer " + key})).status_code == 404
        assert (await client.get(path)).status_code == 401
