"""External clients discover the hosted MCP server and can only use it with delegated access."""

from contextlib import asynccontextmanager

import pytest

from personascore.general.backend.api.client_testing import api_client

pytestmark = [pytest.mark.component, pytest.mark.mongo]


async def test_unconnected_agent_discovers_the_authorization_server(store, monkeypatch):
    """The transport advertises the canonical resource and working OAuth endpoints."""
    async with api_client(store, monkeypatch) as client:
        response = await client.post("/api/mcp", json={})
        assert response.status_code == 401, response.text
        assert "resource_metadata=" in response.headers["WWW-Authenticate"]
        metadata = await client.get("/.well-known/oauth-protected-resource/api/mcp")
        assert metadata.json()["resource"].endswith("/api/mcp")
        issuer = await client.get("/.well-known/oauth-authorization-server")
        assert issuer.json()["code_challenge_methods_supported"] == ["S256"]


@asynccontextmanager
async def connected_agent(store, org_id, monkeypatch, *, browser_auth=False, **reach):
    """Connect a registered client to the real ASGI stack using the owner's explicit grant."""
    import base64
    import hashlib
    import secrets
    from urllib.parse import parse_qs, urlsplit

    import httpx
    import httpx2
    from fastapi import Request
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    from personascore.general.backend.api import app as wiring
    from personascore.general.backend.api.client_testing import TEST_USER
    from personascore.general.backend.config import Settings
    from personascore.general.backend.store import store as storage
    from personascore.general.backend.tenancy.auth import current_user, get_store

    # Keep the production Store constructor, including its optional driver argument, in the dispatch path.
    monkeypatch.setattr(storage, "get_db", lambda: store.db)
    app = wiring.create_app()
    app.dependency_overrides[get_store] = lambda: store

    async def user(request: Request):
        if browser_auth and request.cookies:
            return await current_user(request=request, authorization=None, settings=Settings(), store=store)
        return TEST_USER

    app.dependency_overrides[current_user] = user
    origin = "http://localhost:5470"
    callback = "http://localhost:9234/callback"
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin) as client:
        registration = await client.post(
            "/register",
            json={
                "client_name": "Test agent",
                "redirect_uris": [callback],
                "token_endpoint_auth_method": "none",
                "grant_types": ["authorization_code", "refresh_token"],
            },
        )
        assert registration.status_code == 201, registration.text
        client_id = registration.json()["client_id"]
        start = await client.get(
            "/authorize",
            params={
                "client_id": client_id,
                "response_type": "code",
                "redirect_uri": callback,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": "client-state",
                "resource": origin + "/api/mcp",
            },
        )
        assert start.status_code == 302, start.text
        ticket = parse_qs(urlsplit(start.headers["location"]).query)["request"][0]
        path = f"/api/orgs/{org_id}/agent-connections"
        approval = {"name": "Test agent", "ticket": ticket, **reach}
        assert (await client.post("/api/orgs/org_other/agent-connections", json=approval)).status_code == 404
        assert (await client.get("/api/agent-consent/" + ticket)).json()["callback"] == callback
        approved = await client.post(path, json=approval)
        assert approved.status_code == 200, approved.text
        query = parse_qs(urlsplit(approved.json()).query)
        assert query["state"] == ["client-state"]
        exchange = {
            "grant_type": "authorization_code",
            "code": query["code"][0],
            "client_id": client_id,
            "redirect_uri": callback,
            "code_verifier": verifier,
        }
        assert (await client.post("/token", data={**exchange, "code_verifier": "wrong"})).status_code == 400
        wrong_target = await client.post("/token", data={**exchange, "resource": origin + "/different"})
        assert wrong_target.json().get("error") == "invalid_target"
        issued = await client.post("/token", data=exchange)
        assert issued.status_code == 200, issued.text
        assert (await client.post("/token", data=exchange)).status_code == 400
        refresh = {"grant_type": "refresh_token", "refresh_token": issued.json()["refresh_token"], "client_id": client_id}
        rotated = await client.post("/token", data=refresh)
        assert rotated.status_code == 200, rotated.text
        assert (await client.post("/token", data=refresh)).status_code == 400
        auth = {"Authorization": "Bearer " + rotated.json()["access_token"]}
        async with (
            app.state.agent_manager.run(),
            httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), headers=auth) as wire,
            streamable_http_client(origin + "/api/mcp", http_client=wire) as streams,
            ClientSession(*streams) as session,
        ):
            await session.initialize()
            yield session, client, path, auth
        # Every client must lose access immediately after disconnecting.
        connection = (await client.get(path)).json()["connections"][0]["id"]
        assert (await client.delete(path + "/" + connection)).status_code == 204
        assert (await client.post("/api/mcp", headers=auth, json={})).status_code == 401


async def test_project_consent_authorizes_only_its_project_until_revocation(store, project, monkeypatch):
    """A project reader can discover their project and retrieve its data, with no access to other projects."""
    async with connected_agent(store, project.org_id, monkeypatch, project_id=project.id) as (session, _, _, _):
        assert "get_connection" in {t.name for t in (await session.list_tools()).tools}
        context = await session.call_tool("get_connection", {})
        assert context.structured_content["project_id"] == "acme-onboarding", context.content
        listing = await session.call_tool("list_projects", {"org_id": context.structured_content["org_id"]})
        assert [p["id"] for p in listing.structured_content["items"]] == ["acme-onboarding"]
        after = await session.call_tool(
            "list_projects", {"org_id": context.structured_content["org_id"], "cursor": "acme-onboarding"}
        )
        assert after.structured_content["items"] == []
        invalid = await session.call_tool(
            "list_projects", {"org_id": context.structured_content["org_id"], "cursor": "missing-project"}
        )
        assert invalid.structured_content["code"] == "invalid_request"
        foreign = await session.call_tool("list_projects", {"org_id": "org_other"})
        assert foreign.structured_content["code"] == "not_found"
        response = await session.call_tool("get_project", {"project_id": "acme-onboarding"})
        assert response.structured_content["name"] == project.name, response.content
        refused = await session.call_tool("get_project", {"project_id": "proj_other"})
        assert refused.structured_content["code"] == "not_found"
        from uuid import uuid4

        refused = await session.call_tool(
            "create_persona", {"project_id": project.id, "request_id": str(uuid4()), "name": "Founder"}
        )
        assert refused.structured_content["code"] == "permission_denied"


async def test_rest_exchange_keeps_project_reach_and_ends_with_the_connection(store, project, monkeypatch):
    """An exchanged bearer works only on REST and cannot outlive its parent OAuth grant."""
    async with connected_agent(store, project.org_id, monkeypatch, project_id=project.id) as (_, client, _path, mcp_auth):
        project_path = f"/api/v1/projects/{project.id}"
        assert (await client.get(project_path, headers=mcp_auth)).status_code == 401
        exchange = await client.post("/api/agent-credentials/rest", headers=mcp_auth)
        assert exchange.status_code == 201, exchange.text
        assert exchange.headers["Cache-Control"] == "no-store"
        assert 0 < exchange.json()["expires_in"] <= 900
        rest_auth = {"Authorization": "Bearer " + exchange.json()["access_token"]}
        assert (await client.get(project_path, headers=rest_auth)).status_code == 200
        assert (await client.get("/api/v1/projects/proj_other", headers=rest_auth)).status_code == 404
        assert (await client.post("/api/mcp", headers=rest_auth, json={})).status_code == 401
        assert (await client.post("/api/agent-credentials/rest", headers=rest_auth)).status_code == 401
    async with api_client(store, monkeypatch) as client:
        assert (await client.get(project_path, headers=rest_auth)).status_code == 401


async def test_browser_handoff_is_single_use_and_preserves_project_permissions(store, project, monkeypatch):
    """The existing connection opens the browser without widening its reach or its write permissions."""
    async with connected_agent(store, project.org_id, monkeypatch, project_id=project.id, browser_auth=True) as (
        _,
        client,
        _path,
        mcp_auth,
    ):
        sibling = await client.post(f"/api/orgs/{project.org_id}/projects", json={"name": "Sibling project"})
        assert sibling.status_code == 201, sibling.text
        issue = await client.post("/api/agent-credentials/browser", headers=mcp_auth)
        assert issue.status_code == 201, issue.text
        code = {"code": issue.json()["code"]}
        origin = {"Origin": "http://localhost:5470"}
        redeem = await client.post("/api/agent-credentials/browser/redeem", headers=origin, json=code)
        assert redeem.status_code == 200, redeem.text
        assert "httponly" in redeem.headers["Set-Cookie"].lower()
        assert (await client.post("/api/agent-credentials/browser/redeem", headers=origin, json=code)).status_code == 401
        identity = await client.get("/api/me")
        assert identity.status_code == 200, identity.text
        assert identity.json()["uid"].startswith("agent_")
        assert [workspace["id"] for workspace in identity.json()["orgs"]] == [project.org_id]
        assert identity.json()["orgs"][0]["manage_api_keys"] is False
        assert (await client.get(f"/api/projects/{project.id}")).status_code == 200
        assert (await client.get(f"/api/projects/{sibling.json()['id']}")).status_code == 404
        listing = await client.get(f"/api/orgs/{project.org_id}/projects")
        assert [row["id"] for row in listing.json()] == [project.id]
        assert (await client.put(f"/api/projects/{project.id}/product", headers=origin, json={})).status_code == 403
        assert (await client.get(f"/api/orgs/{project.org_id}/api-keys")).status_code == 403
        client.cookies.clear()


async def test_staged_api_key_is_delivered_privately_and_revoked_with_parent(store, project, monkeypatch):
    """Credential management cannot create wider grants, and the MCP result contains only a receipt."""
    grants = ["read", "credentials"]
    async with connected_agent(store, project.org_id, monkeypatch, workspace_wide=True, grants=grants) as (
        session,
        client,
        _path,
        mcp_auth,
    ):
        request = {"org_id": project.org_id, "project_id": project.id, "name": "CI key"}
        denied = await session.call_tool("prepare_api_key", {**request, "grants": ["run"]})
        assert denied.is_error
        assert denied.structured_content["code"] == "permission_denied"
        staged = await session.call_tool("prepare_api_key", request)
        assert not staged.is_error, staged.content
        assert set(staged.structured_content) == {"delivery_id"}

        path = "/api/agent-credentials/api-key"
        delivered = await client.post(path, headers=mcp_auth, json=staged.structured_content)
        assert delivered.status_code == 201, delivered.text
        assert delivered.headers["Cache-Control"] == "no-store"
        assert (await client.post(path, headers=mcp_auth, json=staged.structured_content)).status_code == 404
        key_headers = {"Authorization": "Bearer " + delivered.json()["secret"]}
        assert (await client.get(f"/api/v1/projects/{project.id}", headers=key_headers)).status_code == 200
    async with api_client(store, monkeypatch) as client:
        assert (await client.get(f"/api/v1/projects/{project.id}", headers=key_headers)).status_code == 401


async def test_agent_can_create_a_researched_persona_in_one_call(store, project, queue, monkeypatch):
    """The wizard prices a new persona once and a retried tool call creates no additional job."""
    from uuid import uuid4

    async with connected_agent(
        store, project.org_id, monkeypatch, project_id=project.id, grants=["read", "write", "run"]
    ) as (session, _, _, _):
        args = {
            "project_id": project.id,
            "request_id": str(uuid4()),
            "name": "Head of product",
            "sections": ["role", "pains"],
        }
        started = await session.call_tool("create_researched_persona", args)
        assert not started.is_error, started.content
        assert started.structured_content["research_job"]["state"] == "queued"
        reservations = await store.wallet.history(project.scope.org)
        tasks = len(queue.tasks)
        retry = await session.call_tool("create_researched_persona", args)
        assert retry.structured_content["id"] == started.structured_content["id"]
        assert await store.wallet.history(project.scope.org) == reservations
        assert len(queue.tasks) == tasks


async def test_concurrent_direct_optimization_starts_share_one_reservation(store, project, queue, monkeypatch):
    """Two overlapping submissions with the same request ID cannot price and reserve twice."""
    from asyncio import gather
    from uuid import uuid4

    from personascore.general.backend.store.store_testing import scorecard
    from personascore.optimizer.backend.runs import TASK

    await store.scorecards.insert(project.scope, scorecard("card_1"))
    await store.wallet.post(project.scope.org, "purchase-mcp-optimizer", "purchase", 100)
    async with connected_agent(store, project.org_id, monkeypatch, project_id=project.id, grants=["read", "run"]) as (
        session,
        _,
        _,
        _,
    ):
        choices = await session.call_tool("list_scorecards", {"project_id": project.id})
        args = {
            "project_id": project.id,
            "name": "Homepage headline",
            "request_id": str(uuid4()),
            "scorecard_ids": [choices.structured_content["scorecards"][0]["id"]],
            "format": {"name": "Headline", "fields": [{"kind": "text", "label": "Headline"}]},
            "size": "quick",
        }
        calls = await gather(*(session.call_tool("start_content_optimization", args) for _ in range(2)))
        successes = [result.structured_content for result in calls if not result.is_error]
        assert successes, [result.content for result in calls]
        replay = await session.call_tool("start_content_optimization", args)
        assert all(result["id"] == replay.structured_content["id"] for result in successes)
        assert len(queue.named(TASK)) == 1
        assert len([entry for entry in await store.wallet.history(project.scope.org) if entry.kind == "reserve"]) == 1


async def test_agent_can_research_then_score_with_one_reservation_per_submission(store, org, queue, files, monkeypatch):
    """Follow the founder's workflow with real MCP calls and deterministic website and model doubles."""
    from uuid import uuid4

    from personascore.general.backend.config import Settings
    from personascore.general.backend.llm.llm_testing import replying
    from personascore.general.backend.store.references import target
    from personascore.general.backend.store.store_testing import scorecard
    from personascore.ontology.backend.enums import CardTemplate
    from personascore.ontology.backend.scope import OrgScope, ProjectScope
    from personascore.ontology.backend.sids import SidKind
    from personascore.personas.backend import research
    from personascore.personas.backend.research_testing import LINK, answer, locate, provider_response, researching
    from personascore.scorecards.backend import runs
    from personascore.scorecards.backend.grading import Finding, Grade
    from personascore.scorecards.backend.templates import template_criteria
    from personascore.sites.backend.capture_testing import FakeCapturer

    grants = ["read", "write", "run", "create_projects"]
    async with connected_agent(store, org.id, monkeypatch, workspace_wide=True, grants=grants) as (session, _, _, _):

        async def call(tool_name, **fields):
            response = await session.call_tool(tool_name, fields)
            assert not response.is_error, response.content
            return response.structured_content

        created = await call(
            "create_project",
            org_id=org.id,
            request_id=str(uuid4()),
            name="Agent demo",
            product_url="https://example.com",
        )
        projects = await call("list_projects", org_id=org.id)
        assert projects["items"] == [created]
        project = created["id"]
        internal_project = await target(store, OrgScope(org.id), SidKind.project, project)
        assert internal_project is not None
        scope = ProjectScope(org.id, internal_project)
        persona = await call("create_persona", project_id=project, request_id=str(uuid4()), name="Head of product")
        job = await call(
            "start_persona_research",
            project_id=project,
            request_id=str(uuid4()),
            persona_id=persona["id"],
        )
        pain = "Teams lose track of competing launches."
        llm, _ = researching(provider_response(answer(pains=[pain]), {pain: [LINK + "thread"]}), store)
        internal_job = await target(store, scope, SidKind.job, job["id"])
        assert internal_job is not None
        await research.execute_research(research.Workbench(store, llm, Settings(), locate), scope, internal_job)
        researched = await call("get_persona", project_id=project, persona_id=persona["id"])
        assert pain in str(researched)
        url = "https://example.com"
        for key in ("a", "b"):
            await store.scorecards.insert(
                scope,
                scorecard(
                    f"card_{key}",
                    name=f"Buyer {key.upper()}",
                    lineage=f"scl_{key}",
                    org_id=scope.org_id,
                    project_id=scope.project_id,
                    criteria=template_criteria(CardTemplate.first_impression),
                ),
            )
        choices = await call("list_scorecards", project_id=project)
        selection = {"scorecard_ids": [item["id"] for item in choices["scorecards"]]}
        assert set(selection["scorecard_ids"]) == {"scorecard:buyer-a@1", "scorecard:buyer-b@1"}
        queued_before_quote = len(queue.tasks)
        wallet_before_quote = await store.wallet.history(scope.org)
        quote = await call(
            "quote_website_score",
            project_id=project,
            request_id=str(uuid4()),
            url=url,
            **selection,
        )
        assert quote["scorecard_ids"] == selection["scorecard_ids"]
        assert quote["url"] == url
        assert len(queue.tasks) == queued_before_quote
        assert await store.wallet.history(scope.org) == wallet_before_quote
        args = {
            "project_id": project,
            "request_id": str(uuid4()),
            "url": url,
            **selection,
        }
        run = await call("start_website_score", **args)
        task_count = len(queue.tasks)
        reservations = await store.wallet.history(scope.org)
        assert await call("start_website_score", **{**args, "project_id": scope.project_id}) == run
        assert len(queue.tasks) == task_count
        assert await store.wallet.history(scope.org) == reservations
        grade = Grade(
            findings=[
                Finding(criterion=c.id, score=72, page=1, evidence="Product screenshot.", improvement="Add a caption.")
                for c in template_criteria(CardTemplate.first_impression)
            ]
        )
        grader, _ = replying(*[grade] * 18, store=store)
        internal_run = await target(store, scope, SidKind.run, run["id"])
        assert internal_run is not None
        await runs.execute_run(runs.Workbench(store, files, grader, FakeCapturer(), Settings()), scope, internal_run)
        assert (await call("get_job_status", project_id=project, job_id=run["job"]["id"]))["state"] == "done"
        detail = await call("get_score_run", project_id=project, run_id=run["id"])
        assert [(item["card_id"], item["score"]) for item in detail["cards"]] == [
            (key, 72) for key in selection["scorecard_ids"]
        ]
        assert "Product screenshot." in str(detail["evaluations"])
        assert detail["evaluations"][0]["card_id"].startswith("scorecard:")
        assert detail["evaluations"][0]["card_id"].endswith("@1")


async def test_owner_loss_and_access_expiry_end_transport_access(store, project, monkeypatch):
    """Neither a live client session nor an unexpired grant can outlive the current owner or access token."""
    from datetime import timedelta

    from personascore.general.backend.store import agent_connections
    from personascore.ontology.backend.enums import MemberRole

    async with connected_agent(store, project.org_id, monkeypatch, project_id=project.id) as (_, client, _, auth):

        async def denied():
            return (await client.post("/api/mcp", headers=auth, json={})).status_code == 401

        with monkeypatch.context() as clock:
            expired = agent_connections.now() + timedelta(minutes=16)
            clock.setattr(agent_connections, "now", lambda: expired)
            assert await denied()
        member = {"org_id": project.org_id, "uid": project.created_by}
        await store.db["memberships"].update_one(member, {"$set": {"role": MemberRole.member}})
        assert await denied()
        await store.db["memberships"].update_one(member, {"$set": {"role": MemberRole.owner}})


async def test_hosted_agent_can_initialize_through_the_configured_proxy_host(store, project, monkeypatch):
    """Firebase replaces Host after OAuth, while unrelated hosts must still fail transport validation."""
    from personascore.general.backend.config import get_settings

    host = "personascore-example.a.run.app"
    monkeypatch.setenv("MCP_PROXY_HOST", host)
    get_settings.cache_clear()
    try:
        async with connected_agent(store, project.org_id, monkeypatch, project_id=project.id) as (_, client, _, auth):
            headers = {**auth, "Accept": "application/json, text/event-stream"}
            body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
            denied = await client.post("/api/mcp", headers={**headers, "Host": "unrelated.example"}, json=body)
            assert denied.status_code == 421
            allowed = await client.post("/api/mcp", headers={**headers, "Host": host}, json=body)
            assert allowed.status_code == 200, allowed.text
            assert "get_connection" in {tool["name"] for tool in allowed.json()["result"]["tools"]}
    finally:
        get_settings.cache_clear()
