"""External clients discover the hosted MCP server and can only use it with delegated access."""

from contextlib import asynccontextmanager

import pytest

from personascore.general.backend.api.client_testing import api_client

pytestmark = [pytest.mark.component, pytest.mark.record_store]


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
async def connected_agent(
    store, workspace_id, monkeypatch, *, browser_auth=False, settings=None, files=None, staging=None, **reach
):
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
    from personascore.general.backend.api import mcp_server
    from personascore.general.backend.api.client_testing import TEST_USER
    from personascore.general.backend.config import Settings
    from personascore.general.backend.store import store as storage
    from personascore.general.backend.store.files import get_files
    from personascore.general.backend.tenancy.auth import current_user, get_store

    # Keep the production Store constructor, including its optional driver argument, in the dispatch path.
    monkeypatch.setattr(storage, "get_db", lambda: store.db)
    if settings:
        monkeypatch.setattr(wiring, "get_settings", lambda: settings)
    if files or staging:

        class TestAgentTools(mcp_server.AgentTools):
            def __init__(self, agent_settings):
                super().__init__(agent_settings)
                from personascore.sites.backend.document_routes import quarantine

                if files:
                    self.api.dependency_overrides[get_files] = lambda: files
                if staging:
                    self.api.dependency_overrides[quarantine] = lambda: staging

        monkeypatch.setattr(mcp_server, "AgentTools", TestAgentTools)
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
        path = f"/api/workspaces/{workspace_id}/agent-connections"
        approval = {"name": "Test agent", "ticket": ticket, **reach}
        assert (await client.post("/api/workspaces/workspace_other/agent-connections", json=approval)).status_code == 404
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
        lost = await client.post("/token", data=refresh)
        assert lost.status_code == 200, lost.text
        # A client that never received that answer retries with the token it holds, and gets a newer pair.
        rotated = await client.post("/token", data=refresh)
        assert rotated.status_code == 200, rotated.text
        assert rotated.json()["access_token"] != lost.json()["access_token"]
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
        connection = (await client.get(path)).json()["connections"][0]
        if connection["revoked_at"] is None:
            assert (await client.delete(path + "/" + connection["id"])).status_code == 204
        assert (await client.post("/api/mcp", headers=auth, json={})).status_code == 401


async def test_project_consent_authorizes_only_its_project_until_revocation(store, project, monkeypatch):
    """A project reader can discover their project and retrieve its data, with no access to other projects."""
    async with connected_agent(store, project.workspace_id, monkeypatch, project_id=project.id) as (session, _, _, _):
        assert "get_connection" in {t.name for t in (await session.list_tools()).tools}
        context = await session.call_tool("get_connection", {})
        assert context.structured_content["project_id"] == "acme-onboarding", context.content
        listing = await session.call_tool("list_projects", {"workspace_slug": context.structured_content["workspace_slug"]})
        assert [p["id"] for p in listing.structured_content["items"]] == ["acme-onboarding"]
        after = await session.call_tool(
            "list_projects", {"workspace_slug": context.structured_content["workspace_slug"], "cursor": "acme-onboarding"}
        )
        assert after.structured_content["items"] == []
        invalid = await session.call_tool(
            "list_projects", {"workspace_slug": context.structured_content["workspace_slug"], "cursor": "missing-project"}
        )
        assert invalid.structured_content["code"] == "invalid_request"
        foreign = await session.call_tool("list_projects", {"workspace_slug": "other-workspace"})
        assert foreign.structured_content["code"] == "not_found"
        response = await session.call_tool("get_project", {"project_id": "acme-onboarding"})
        assert response.structured_content["name"] == project.name, response.content
        refused = await session.call_tool("get_project", {"project_id": "proj_other"})
        assert refused.structured_content["code"] == "not_found"
        from uuid import uuid4

        refused = await session.call_tool(
            "create_persona", {"project_id": project.id, "idempotency_key": str(uuid4()), "name": "Founder"}
        )
        assert refused.structured_content["code"] == "permission_denied"


async def test_rest_exchange_keeps_project_reach_and_ends_with_the_connection(store, project, monkeypatch):
    """An exchanged bearer works only on REST and cannot outlive its parent OAuth grant."""
    async with connected_agent(store, project.workspace_id, monkeypatch, project_id=project.id) as (
        _,
        client,
        _path,
        mcp_auth,
    ):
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
    async with connected_agent(store, project.workspace_id, monkeypatch, project_id=project.id, browser_auth=True) as (
        _,
        client,
        _path,
        mcp_auth,
    ):
        sibling = await client.post(f"/api/workspaces/{project.workspace_id}/projects", json={"name": "Sibling project"})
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
        assert identity.json()["user_id"].startswith("agent_")
        assert [workspace["id"] for workspace in identity.json()["workspaces"]] == [project.workspace_id]
        assert identity.json()["workspaces"][0]["manage_api_keys"] is False
        assert (await client.get(f"/api/projects/{project.id}")).status_code == 200
        assert (await client.get(f"/api/projects/{project.id}/scorecards")).status_code == 200
        assert (await client.get(f"/api/projects/{project.id}/improvements")).status_code == 200
        assert (await client.get(f"/api/projects/{sibling.json()['id']}")).status_code == 404
        listing = await client.get(f"/api/workspaces/{project.workspace_id}/projects")
        assert [row["id"] for row in listing.json()] == [project.id]
        assert (await client.put(f"/api/projects/{project.id}/product", headers=origin, json={})).status_code == 403
        assert (await client.get(f"/api/workspaces/{project.workspace_id}/api-keys")).status_code == 403
        client.cookies.clear()


async def test_staged_api_key_is_delivered_privately_and_revoked_with_parent(store, project, monkeypatch):
    """Credential management cannot create wider grants, and the MCP result contains only a receipt."""
    grants = ["read", "credentials"]
    async with connected_agent(store, project.workspace_id, monkeypatch, workspace_wide=True, grants=grants) as (
        session,
        client,
        _path,
        mcp_auth,
    ):
        request = {"workspace_slug": "test-workspace", "project_id": project.id, "name": "CI key"}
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
        listing = (await call(session, "list_api_keys", workspace_slug="test-workspace"))["value"]
        key = listing[0]["id"]
        rotation = await call(session, "prepare_api_key_rotation", workspace_slug="test-workspace", key_id=key)
        replacement = await client.post(path, headers=mcp_auth, json=rotation)
        assert replacement.status_code == 201, replacement.text
        await call(session, "revoke_api_key", workspace_slug="test-workspace", key_id=key)
        assert (await client.get(f"/api/v1/projects/{project.id}", headers=key_headers)).status_code == 401
        key_headers = {"Authorization": "Bearer " + replacement.json()["secret"]}
        assert (await client.get(f"/api/v1/projects/{project.id}", headers=key_headers)).status_code == 200
        connections = (await call(session, "list_agent_connections", workspace_slug="test-workspace"))["connections"]
        await call(session, "revoke_agent_connection", workspace_slug="test-workspace", connection=connections[0]["id"])
    async with api_client(store, monkeypatch) as client:
        assert (await client.get(f"/api/v1/projects/{project.id}", headers=key_headers)).status_code == 401


async def test_agent_can_create_a_researched_persona_in_one_call(store, project, queue, monkeypatch):
    """The wizard prices a new persona once and a retried tool call creates no additional job."""
    from uuid import uuid4

    async with connected_agent(
        store, project.workspace_id, monkeypatch, project_id=project.id, grants=["read", "write", "run"]
    ) as (session, _, _, _):
        args = {
            "project_id": project.id,
            "request_id": str(uuid4()),
            "name": "Head of product",
            "research_modules": ["role", "pains"],
        }
        quote = await call(session, "quote_new_persona_research", project_id=project.id, request_id=args["request_id"])
        assert not queue.tasks
        args["quote_id"] = quote["id"]
        started = await session.call_tool("create_researched_persona", args)
        assert not started.is_error, started.content
        assert started.structured_content["research_job"]["state"] == "queued"
        reservations = await store.wallet.history(project.scope.workspace)
        tasks = len(queue.tasks)
        retry = await session.call_tool("create_researched_persona", args)
        assert retry.structured_content["id"] == started.structured_content["id"]
        assert await store.wallet.history(project.scope.workspace) == reservations
        assert len(queue.tasks) == tasks


async def test_concurrent_direct_ai_improvement_starts_share_one_reservation(store, project, queue, monkeypatch):
    """Two overlapping submissions with the same request ID cannot price and reserve twice."""
    from asyncio import gather
    from uuid import uuid4

    from personascore.general.backend.store.store_testing import scorecard
    from personascore.improvements.backend.writing import TASK

    await store.scorecards.insert(project.scope, scorecard("card_1"))
    await store.wallet.post(project.scope.workspace, "purchase-mcp-optimizer", "purchase", 100)
    async with connected_agent(store, project.workspace_id, monkeypatch, project_id=project.id, grants=["read", "run"]) as (
        session,
        _,
        _,
        _,
    ):
        choices = await session.call_tool("list_runnable_scorecard_revisions", {"project_id": project.id})
        args = {
            "project_id": project.id,
            "name": "Homepage headline",
            "request_id": str(uuid4()),
            "scorecard_revision_ids": [choices.structured_content["scorecard_revisions"][0]["scorecard_revision_id"]],
            "format": {"name": "Headline", "fields": [{"kind": "text", "label": "Headline"}]},
            "size": "quick",
        }
        quote = await call(
            session,
            "quote_ai_improvement",
            project_id=project.id,
            scorecard_revision_ids=args["scorecard_revision_ids"],
            size=args["size"],
        )
        assert quote["shortfall_credits"] == "0"
        assert not queue.named(TASK)
        calls = await gather(*(session.call_tool("start_ai_improvement", args) for _ in range(2)))
        successes = [result.structured_content for result in calls if not result.is_error]
        assert successes, [result.content for result in calls]
        replay = await session.call_tool("start_ai_improvement", args)
        assert all(result["id"] == replay.structured_content["id"] for result in successes)
        assert len(queue.named(TASK)) == 1
        assert len([entry for entry in await store.wallet.history(project.scope.workspace) if entry.kind == "reserve"]) == 1
        listing = await call(session, "list_improvements", project_id=project.id)
        assert [item["mode"] for item in listing["value"]] == ["ai"]
        improvement = await call(
            session,
            "get_improvement",
            project_id=project.id,
            improvement_id=replay.structured_content["id"],
        )
        assert improvement["versions"] == []
        status = await call(session, "get_job", project_id=project.id, job_id=improvement["ai"]["job"]["id"])
        assert status["state"] == "queued"


async def test_agent_can_research_then_score_with_one_reservation_per_submission(
    store, workspace, queue, files, monkeypatch
):
    """Follow the founder's workflow with real MCP calls and deterministic website and model doubles."""
    from base64 import b64decode
    from uuid import uuid4

    from mcp.types import BlobResourceContents, EmbeddedResource

    from personascore.general.backend.api.client_testing import TEST_USER
    from personascore.general.backend.config import Settings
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
    from personascore.sites.backend.capture_testing import FAKE_PDF, FakeCapturer

    grants = ["read", "write", "run", "create_projects", "team"]
    settings = Settings(directory_reviewer_user_ids=[TEST_USER.user_id])
    async with connected_agent(
        store, workspace.id, monkeypatch, settings=settings, files=files, workspace_wide=True, grants=grants
    ) as (
        session,
        _,
        _,
        _,
    ):

        async def call(tool_name, **fields):
            response = await session.call_tool(tool_name, fields)
            assert not response.is_error, response.content
            return response.structured_content

        discovery = await call("get_connection")
        workspace_slug = discovery["workspace_slug"]
        created = await call(
            "create_project",
            workspace_slug=workspace_slug,
            idempotency_key=str(uuid4()),
            name="Agent demo",
            product={"url": "https://example.com"},
        )
        projects = await call("list_projects", workspace_slug=workspace_slug)
        assert projects["items"] == [created]
        project = created["id"]
        internal_project = await target(store, WorkspaceScope(workspace.id), SidKind.project, project)
        assert internal_project is not None
        scope = ProjectScope(workspace.id, internal_project)
        persona = await call("create_persona", project_id=project, idempotency_key=str(uuid4()), name="Head of product")
        quote = await call(
            "quote_persona_research",
            project_id=project,
            idempotency_key=str(uuid4()),
            persona_id=persona["id"],
        )
        assert quote["persona_id"] == persona["id"]
        job = await call(
            "start_persona_research",
            project_id=project,
            idempotency_key=str(uuid4()),
            persona_id=persona["id"],
        )
        pain = "Teams lose track of competing launches."
        llm, _ = researching(provider_response(answer(pains=[pain]), {pain: [LINK + "thread"]}), store)
        internal_job = await target(store, scope, SidKind.job, job["id"])
        assert internal_job is not None
        await research.execute_research(research.Workbench(store, llm, Settings(), locate), scope, internal_job)
        researched = await call("get_persona", project_id=project, persona_id=persona["id"])
        assert pain in str(researched)
        persona_key = {"project_id": project, "persona_id": persona["id"]}
        preview = (await call("get_persona_sharing", **persona_key))["preview"]
        await call(
            "share_persona",
            **persona_key,
            action="submit",
            snapshot_version=preview["snapshot_version"],
            publisher="Fixture team",
        )
        pending = (await call("list_directory_reviews"))["value"][0]
        await call(
            "review_directory_persona", key=pending["id"], snapshot_version=pending["snapshot_version"], decision="approve"
        )
        assert (await call("list_directory_personas"))["entries"][0]["id"] == pending["id"]
        url = "https://example.com"
        for key in ("a", "b"):
            await store.scorecards.insert(
                scope,
                scorecard(
                    f"card_{key}",
                    name=f"Buyer {key.upper()}",
                    scorecard_id=f"scl_{key}",
                    workspace_id=scope.workspace_id,
                    project_id=scope.project_id,
                    criteria=template_criteria(CardTemplate.first_impression),
                ),
            )
        choices = await call("list_runnable_scorecard_revisions", project_id=project)
        selection = {"scorecard_revision_ids": [item["scorecard_revision_id"] for item in choices["scorecard_revisions"]]}
        assert set(selection["scorecard_revision_ids"]) == {"scorecard:buyer-a@1", "scorecard:buyer-b@1"}
        queued_before_quote = len(queue.tasks)
        wallet_before_quote = await store.wallet.history(scope.workspace)
        quote = await call(
            "quote_website_score",
            project_id=project,
            idempotency_key=str(uuid4()),
            url=url,
            **selection,
        )
        assert quote["scorecard_revision_ids"] == selection["scorecard_revision_ids"]
        assert quote["url"] == url
        assert len(queue.tasks) == queued_before_quote
        assert await store.wallet.history(scope.workspace) == wallet_before_quote
        args = {
            "project_id": project,
            "idempotency_key": str(uuid4()),
            "url": url,
            **selection,
        }
        run = await call("start_website_score", **args)
        task_count = len(queue.tasks)
        reservations = await store.wallet.history(scope.workspace)
        assert await call("start_website_score", **{**args, "project_id": scope.project_id}) == run
        assert len(queue.tasks) == task_count
        assert await store.wallet.history(scope.workspace) == reservations
        findings = [
            Finding(criterion=c.id, score=72, page=1, evidence="Product screenshot.", improvement="Add a caption.")
            for c in template_criteria(CardTemplate.first_impression)
        ]
        grader = replying_with_findings(findings, store=store)
        internal_run = await target(store, scope, SidKind.run, run["id"])
        assert internal_run is not None
        await runs.execute_run(runs.Workbench(store, files, grader, FakeCapturer(), Settings()), scope, internal_run)
        assert (await call("get_job", project_id=project, job_id=run["job"]["id"]))["state"] == "done"
        detail = await call("get_score_run", project_id=project, run_id=run["id"])
        assert [(item["scorecard_revision_id"], item["score"]) for item in detail["evaluation_summaries"]] == [
            (key, 72) for key in selection["scorecard_revision_ids"]
        ]
        assert "Product screenshot." in str(detail["evaluations"])
        assert detail["evaluations"][0]["scorecard_revision_id"].startswith("scorecard:")
        assert detail["evaluations"][0]["scorecard_revision_id"].endswith("@1")
        captured = await session.call_tool(
            "download_scoring_evidence", {"project_id": project, "evidence_id": detail["evidence"]["id"]}
        )
        assert not captured.is_error, captured.content
        item = captured.content[0]
        assert isinstance(item, EmbeddedResource)
        assert isinstance(item.resource, BlobResourceContents)
        assert item.resource.mime_type == "application/pdf"
        assert b64decode(item.resource.blob) == FAKE_PDF


async def test_owner_loss_and_access_expiry_end_transport_access(store, project, monkeypatch):
    """Neither a live client session nor an unexpired grant can outlive the current owner or access token."""
    from datetime import timedelta

    from personascore.general.backend.store import agent_connections
    from personascore.ontology.backend.enums import MemberRole

    async with connected_agent(store, project.workspace_id, monkeypatch, project_id=project.id) as (_, client, _, auth):

        async def denied():
            return (await client.post("/api/mcp", headers=auth, json={})).status_code == 401

        with monkeypatch.context() as clock:
            expired = agent_connections.now() + timedelta(minutes=16)
            clock.setattr(agent_connections, "now", lambda: expired)
            assert await denied()
        member = {"workspace_id": project.workspace_id, "user_id": project.created_by}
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
        async with connected_agent(store, project.workspace_id, monkeypatch, project_id=project.id) as (_, client, _, auth):
            headers = {**auth, "Accept": "application/json, text/event-stream"}
            body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
            denied = await client.post("/api/mcp", headers={**headers, "Host": "unrelated.example"}, json=body)
            assert denied.status_code == 421
            allowed = await client.post("/api/mcp", headers={**headers, "Host": host}, json=body)
            assert allowed.status_code == 200, allowed.text
            assert "get_connection" in {tool["name"] for tool in allowed.json()["result"]["tools"]}
    finally:
        get_settings.cache_clear()


async def call(session, tool_name, *, error=None, **fields):
    """Call a discovered tool and check its machine-readable result through the SDK."""
    response = await session.call_tool(tool_name, fields)
    assert response.is_error == (error is not None), (tool_name, response.content)
    if error:
        assert response.structured_content["code"] == error, (tool_name, response.content)
    return response.structured_content


async def test_workspace_invitation_can_be_sent_and_revoked_through_mcp(store, workspace, monkeypatch):
    """The advertised invitation input reaches the team handler with the recipient email."""
    from personascore.ontology.backend.enums import MemberRole
    from personascore.workspace.backend import team

    sent = []

    async def send(_settings, record, _name):
        sent.append(record.email)
        return True

    monkeypatch.setattr(team, "send_invitation", send)
    await store.memberships.add(workspace.id, "mcp-member", MemberRole.member)
    async with connected_agent(store, workspace.id, monkeypatch, workspace_wide=True, grants=["read", "team"]) as (
        session,
        _,
        _,
        _,
    ):
        key = {"workspace_slug": (await call(session, "get_connection"))["workspace_slug"]}
        renamed = await call(session, "rename_workspace", **key, name="MCP fixture")
        assert renamed["success"]
        email = "mcp-recipient@example.com"
        invitation = await call(session, "invite_workspace_member", **key, email=email)
        assert invitation["delivery"] == "sent"
        assert sent == [email]
        team_view = await call(session, "get_workspace_team", **key)
        assert team_view["name"] == "MCP fixture"
        assert team_view["invitations"] == [invitation]
        await call(session, "revoke_workspace_invitation", **key, token=invitation["token"])
        assert not (await call(session, "get_workspace_team", **key))["invitations"]
        await call(session, "set_workspace_member_role", **key, user_id="mcp-member", role="owner")
        roster = (await call(session, "get_workspace_team", **key))["members"]
        assert next(member for member in roster if member["user_id"] == "mcp-member")["role"] == "owner"
        await call(session, "remove_workspace_member", **key, user_id="mcp-member")
        assert all(
            member["user_id"] != "mcp-member" for member in (await call(session, "get_workspace_team", **key))["members"]
        )


async def test_missing_resource_slugs_do_not_route_to_other_tools(store, project, monkeypatch):
    """A static route name supplied as a slug still means the requested resource is absent."""
    async with connected_agent(store, project.workspace_id, monkeypatch, project_id=project.id) as (session, _, _, _):
        key = {"project_id": (await call(session, "get_connection"))["project_id"]}
        await call(session, "get_persona", **key, persona_id="suggestions", error="not_found")
        await call(session, "get_scorecard", **key, scorecard_id="templates", error="not_found")


async def test_scorecard_history_accepts_the_stable_id_from_list_scorecards(store, project, monkeypatch):
    """The scorecard SID from the library identifies the entire history."""
    from personascore.general.backend.store.store_testing import scorecard

    await store.scorecards.insert(project.scope, scorecard("card_1"))
    async with connected_agent(store, project.workspace_id, monkeypatch, project_id=project.id) as (session, _, _, _):
        key = {"project_id": (await call(session, "get_connection"))["project_id"]}
        (scorecard,) = (await call(session, "list_scorecards", **key))["value"]
        scorecard_id = scorecard["scorecard_id"]
        revision = (await call(session, "list_runnable_scorecard_revisions", **key))["scorecard_revisions"][0][
            "scorecard_revision_id"
        ]
        assert (await call(session, "list_scorecard_runs", **key, scorecard_id=scorecard_id))["value"] == []
        await call(session, "list_scorecard_runs", **key, scorecard_id=revision, error="not_found")


async def test_agent_can_use_score_run_references_to_start_and_decide_a_you_revise_improvement(store, project, monkeypatch):
    """The improvement tools consume the run IDs returned by the project history."""
    from datetime import UTC, datetime

    from personascore.general.backend.store.store_testing import job, run_card, score_run, scorecard

    await store.scorecards.insert(project.scope, scorecard("card_1"))
    await store.jobs.insert(project.scope, job(state="done"))
    for day, key in enumerate(["run_before", "run_after"], start=1):
        await store.score_runs.insert(
            project.scope,
            score_run(key, created_at=datetime(2026, 1, day, tzinfo=UTC), cards=[run_card("card_1", score=62)]),
        )
    async with connected_agent(
        store, project.workspace_id, monkeypatch, project_id=project.id, grants=["read", "run", "write"]
    ) as (
        session,
        _,
        _,
        _,
    ):
        key = {"project_id": (await call(session, "get_connection"))["project_id"]}
        after, before = (await call(session, "list_score_runs", **key))["items"]
        assert (await call(session, "list_improvements", **key))["value"] == []
        made = await call(session, "start_improvement", **key, starting_version_id=before["id"], name="Clarify pricing")
        assert (made["mode"], made["version_count"]) == ("human", 1)
        await call(
            session,
            "decide_improvement",
            **key,
            improvement_id=made["id"],
            version_id=before["id"],
            note="Keep the new pricing table",
            error="conflict",
        )
        closed = await call(
            session,
            "decide_improvement",
            **key,
            improvement_id=made["id"],
            version_id=after["id"],
            note="Keep the new pricing table",
        )
        assert closed["decision"]["note"] == "Keep the new pricing table"
        assert (await call(session, "list_improvements", **key))["value"] == [closed]


async def test_agent_can_pass_a_persona_reference_to_committees_and_scorecards(store, project, monkeypatch):
    """Project persona IDs work in nested committee members, scorecard sources and library filters."""
    from uuid import uuid4

    sibling = await store.projects.insert(
        project.scope.workspace, project.model_copy(update={"id": "proj_sibling", "name": "Sibling project"})
    )
    async with connected_agent(
        store, project.workspace_id, monkeypatch, project_id=project.id, grants=["read", "write", "run"]
    ) as (
        session,
        _,
        _,
        _,
    ):
        key = {"project_id": (await call(session, "get_connection"))["project_id"]}
        persona = await call(session, "create_persona", **key, idempotency_key=str(uuid4()), name="Operations lead")
        assert (await call(session, "list_personas", **key, limit=1))["items"][0]["id"] == persona["id"]
        ref = {"kind": "project", "persona_id": persona["id"]}
        member = {"persona_ref": ref, "authoring_weight": 3}
        await call(session, "create_committee", project_id=sibling.id, name="Ops team", members=[member], error="not_found")
        committee = await call(session, "create_committee", **key, name="Ops team", members=[member])
        ckey = {**key, "committee_id": committee["id"]}
        assert (await call(session, "get_committee", **ckey))["members"][0]["authoring_weight"] == 3
        updated = await call(session, "update_committee", **ckey, members=[{**member, "authoring_weight": 2}])
        assert (await call(session, "list_committees", **key))["value"] == [updated]
        templates = (await call(session, "list_scorecard_templates", **key))["value"]
        card = await call(
            session,
            "create_scorecard",
            **key,
            request_id=str(uuid4()),
            name="Clarity",
            origin="template",
            template=templates[0]["template"],
            authoring_source={"kind": "personas", "persona_refs": [ref]},
        )
        found = await call(session, "list_scorecards", **key, persona=persona["id"])
        assert [item["scorecard_revision_id"] for item in found["value"]] == [card["scorecard_revision_id"]]
        assert (await call(session, "get_scorecard", **key, scorecard_id=card["scorecard_id"]))[
            "scorecard_revision_id"
        ] == card["scorecard_revision_id"]
        edited = await call(
            session,
            "publish_scorecard_revision",
            **key,
            scorecard_id=card["scorecard_id"],
            base_scorecard_revision_id=card["scorecard_revision_id"],
            name="Clarity for buyers",
        )
        assert edited["name"] == "Clarity for buyers"
        await call(session, "set_scorecard_archived", **key, scorecard_id=edited["scorecard_id"], archived=True)
        assert (await call(session, "list_scorecards", **key, persona=persona["id"]))["value"] == []
        await call(session, "set_scorecard_archived", **key, scorecard_id=edited["scorecard_id"], archived=False)
        await call(session, "delete_committee", **ckey)
        await call(session, "delete_persona", **key, persona_id=persona["id"])
        await call(session, "get_persona", **key, persona_id=persona["id"], error="not_found")


async def test_agent_can_prepare_product_and_follow_queued_jobs(store, project, monkeypatch):
    """Product setup and draft tools return job IDs that can be polled through the same connection."""
    from uuid import uuid4

    from personascore.general.backend.store.jobs import JobPatch
    from personascore.general.backend.store.references import target
    from personascore.ontology.backend.enums import JobState
    from personascore.ontology.backend.sids import SidKind

    async with connected_agent(
        store, project.workspace_id, monkeypatch, project_id=project.id, grants=["read", "run", "write"]
    ) as (
        session,
        _,
        _,
        _,
    ):
        key = {"project_id": (await call(session, "get_connection"))["project_id"]}
        brief = "Software that helps operators track shipments."
        changed = await call(session, "replace_product", **key, product={"url": "https://example.com", "description": brief})
        assert changed["product"]["description"] == brief
        analyzed = await call(session, "start_product_analysis", **key, idempotency_key=str(uuid4()))
        product = await call(session, "get_product", **key)
        assert product["analysis_job"]["id"] == analyzed["id"]
        suggested = await call(session, "start_persona_suggestions", **key, idempotency_key=str(uuid4()))
        assert (await call(session, "get_persona_suggestions", **key))["job"]["id"] == suggested["id"]
        draft = await call(
            session,
            "start_scorecard_draft",
            **key,
            request_id=str(uuid4()),
            name="Shipping clarity",
            description="Assess whether the page explains shipment visibility.",
            authoring_source={"kind": "none"},
        )
        assert (await call(session, "get_scorecard_draft_for_job", **key, job_id=draft["id"]))["criteria"] is None
        internal = await target(store, project.scope, SidKind.job, suggested["id"])
        await store.jobs.update(project.scope, internal, JobPatch(state=JobState.failed, error="Model fixture unavailable."))
        status = await call(session, "get_job", **key, job_id=suggested["id"])
        assert (status["state"], status["error"]) == ("failed", "Model fixture unavailable.")


async def test_agent_can_check_and_manage_content_formats(store, project, monkeypatch):
    """Validate generated field keys and use the returned format ID for edits and deletion."""
    async with connected_agent(
        store, project.workspace_id, monkeypatch, project_id=project.id, grants=["read", "write"]
    ) as (
        session,
        _,
        _,
        _,
    ):
        key = {"project_id": project.id}
        assert (await call(session, "list_content_format_templates", **key))["value"]
        fields = [{"kind": "text", "label": "Product headline"}]
        checked = await call(session, "check_content_format", **key, name="Homepage", fields=fields)
        assert checked["fields"][0]["key"] == "product_headline"
        saved = await call(session, "save_content_format", **key, name="Homepage", fields=fields)
        assert (await call(session, "list_content_formats", **key))["value"] == [saved]
        await call(session, "replace_content_format", **key, format_id=saved["id"], name="Pricing", fields=fields)
        assert (await call(session, "list_content_formats", **key))["value"][0]["name"] == "Pricing"
        await call(session, "delete_content_format", **key, format_id=saved["id"])
        assert (await call(session, "list_content_formats", **key))["value"] == []


async def test_agent_can_share_import_and_revoke_a_persona(store, project, monkeypatch):
    """Copy the exact version from a share link and verify its revocation through MCP."""
    from uuid import uuid4

    from personascore.general.backend.store.store_testing import persona, scorecard

    await store.personas.insert(project.scope, persona("per_legacy", character=None))
    await store.scorecards.insert(project.scope, scorecard("card_legacy"))
    async with connected_agent(
        store, project.workspace_id, monkeypatch, project_id=project.id, grants=["read", "write", "run"]
    ) as (
        session,
        _,
        _,
        _,
    ):
        key = {"project_id": project.id}
        pkey = {**key, "persona_id": "per_legacy"}
        cards = (await call(session, "list_runnable_scorecard_revisions", **key))["scorecard_revisions"]
        for tool, args in (
            ("generate_persona_character", pkey),
            ("generate_scorecard_avatar", {**key, "card_id": cards[0]["scorecard_id"]}),
        ):
            job = await call(session, tool, **args)
            assert (await call(session, "get_job", **key, job_id=job["id"]))["state"] == "queued"
        preview = (await call(session, "get_persona_sharing", **pkey))["preview"]
        fields = {**pkey, "publisher": "Fixture team", "snapshot_version": preview["snapshot_version"]}
        await call(session, "share_persona", **fields, action="submit", error="conflict")
        shared = await call(session, "share_persona", **fields, action="link")
        assert (await call(session, "list_directory_personas"))["entries"] == []
        snapshot = await call(session, "get_directory_persona", key=shared["share_token"])
        copied = await call(
            session,
            "import_directory_persona",
            **key,
            key=shared["share_token"],
            snapshot_version=snapshot["snapshot_version"],
            request_id=str(uuid4()),
        )
        assert copied["name"] == snapshot["name"]
        await call(session, "list_directory_reviews", error="permission_denied")
        await call(session, "revoke_persona_link", **pkey)
        await call(session, "get_directory_persona", key=shared["share_token"], error="not_found")


async def test_agent_billing_can_read_history_and_start_sandbox_checkout(store, workspace, monkeypatch):
    """Use the published pack and history cursor with a local Stripe double."""
    from types import SimpleNamespace
    from uuid import uuid4

    from personascore.general.backend.billing import routes
    from personascore.general.backend.config import Settings

    async def create_async(*, params, options):
        assert params["client_reference_id"] == options["idempotency_key"]
        return SimpleNamespace(livemode=False, url="https://checkout.stripe.test/local", id="cs_mcp_fixture")

    sessions = SimpleNamespace(create_async=create_async)
    monkeypatch.setattr(
        routes.stripe,
        "StripeClient",
        lambda _: SimpleNamespace(v1=SimpleNamespace(checkout=SimpleNamespace(sessions=sessions))),
    )
    settings = Settings(stripe_secret_key="sk_test_local", stripe_webhook_secret="whsec_fixture")
    async with connected_agent(
        store,
        workspace.id,
        monkeypatch,
        settings=settings,
        workspace_wide=True,
        grants=["read", "billing"],
    ) as (session, _, _, _):
        key = {"workspace_slug": (await call(session, "get_connection"))["workspace_slug"]}
        wallet = await call(session, "get_workspace_billing", **key)
        assert wallet["history"] and wallet["packs"]
        previous = await call(session, "get_workspace_billing", **key, before=wallet["history"][-1]["sequence"])
        assert previous["history"] == []
        checkout = await call(
            session,
            "start_checkout",
            **key,
            pack=wallet["packs"][0]["id"],
            request_id=str(uuid4()),
        )
        assert checkout["url"] == "https://checkout.stripe.test/local"
        assert (await call(session, "get_workspace_billing", **key))["balance_credits"] == wallet["balance_credits"]


async def test_agent_upload_exposes_transfer_capability_only_in_host_metadata(store, project, monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    secret = "https://storage.example/private-session"

    async def begin(*args):
        return secret

    staging = SimpleNamespace(begin_upload=begin)
    async with connected_agent(
        store, project.workspace_id, monkeypatch, staging=staging, project_id=project.id, grants=["read", "run"]
    ) as (session, _, _, _):
        params = {"idempotency_key": str(uuid4()), "project_id": "acme-onboarding"}
        received = await session.call_tool(
            "begin_document_upload", {**params, "filename": "draft.md", "sha256": "a" * 64, "size": 10}
        )
        assert not received.is_error, received.content
        assert received.meta == {"upload_url": secret} and secret not in str(received.content)
        uid = received.structured_content["document_id"]
        assert received.structured_content["browser_url"].endswith("?upload=" + uid)
        status = await session.call_tool("get_document_status", {"project_id": params["project_id"], "document_id": uid})
        assert status.structured_content["state"] == "waiting"
        human = await session.call_tool("request_document_handoff", params)
        assert not human.is_error and human.structured_content["document_id"] != uid
