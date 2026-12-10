"""Live updates: the event log, its coalescing writer, the per-instance hub and the SSE stream."""

from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest

from personascore.conftest import PROJECT_ID, USER_ID
from personascore.general.backend.api import app as app_module
from personascore.general.backend.api.app import create_app
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.events import log as events
from personascore.general.backend.events.hub import RESET, EventHub
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.ontology.backend import now

# Every test writes the event log in a real MongoDB, and each exercises the log, the hub or the stream through
# its public interface.
pytestmark = [pytest.mark.record_store, pytest.mark.component]

APP_ORIGIN = "https://app.personascore.example"


def parse(body: str) -> list[tuple[str, dict | None, str | None]]:
    """SSE text -> [(event, data, id)], ignoring comments and the retry hint."""
    out = []
    for block in body.split("\n\n"):
        fields: dict[str, str] = {}
        for line in block.splitlines():
            if line.startswith(":") or ":" not in line:
                continue
            k, v = line.split(":", 1)
            fields[k] = v.strip()
        if "event" in fields:
            out.append((fields["event"], json.loads(fields["data"]), fields.get("id")))
    return out


# ---- the log ----------------------------------------------------------------- #


async def test_append_numbers_events_per_project_and_keeps_only_known_topics(store: Store):
    a1 = await events.append(store.db, "proj_a", ["jobs", "users", "jobs"])
    a2 = await events.append(store.db, "proj_a", ["score_runs"])
    b1 = await events.append(store.db, "proj_b", ["scoring_evidence"])
    assert (a1["seq"], a2["seq"], b1["seq"]) == (1, 2, 1)
    assert a1["topics"] == ["jobs"]
    assert await events.latest_seq(store.db, "proj_a") == 2 and await events.latest_seq(store.db, "nope") == 0
    assert [e["seq"] for e in await events.since(store.db, "proj_a", 0, 10)] == [1, 2]
    assert [e["seq"] for e in await events.since(store.db, "proj_a", 1, 10)] == [2]
    with pytest.raises(ValueError, match="no known topics"):
        await events.append(store.db, "proj_a", ["users"])


async def test_project_events_coalesce_a_burst_into_one_notice(store: Store):
    ev = events.ProjectEvents(store.db, PROJECT_ID, interval=0.2)
    for _ in range(500):
        ev.touch_collection("personas")
        ev.touch_collection("scorecard_evaluations")
        ev.touch_collection("llm_calls")  # never reaches a browser
    await ev.flush()
    await ev.flush()  # nothing pending: writes nothing
    logged = await events.since(store.db, PROJECT_ID, 0, 10)
    assert [e["topics"] for e in logged] == [["personas", "score_runs"]]

    ev.touch("jobs")  # the timer writes it without an explicit flush
    deadline = time.monotonic() + 2
    # The sequence is allocated before the write. Wait for the committed notice itself.
    while not (notices := await events.since(store.db, PROJECT_ID, 1, 10)) and time.monotonic() < deadline:  # noqa: ASYNC110  # polls MongoDB, which offers no event to await
        await asyncio.sleep(0.02)
    assert [notice["topics"] for notice in notices] == [["jobs"]], f"Expected a committed timer notice, saw {notices}"
    await ev.aclose()


# ---- the hub ----------------------------------------------------------------- #


@pytest.mark.slow
async def test_hub_follows_the_log_and_fans_out_only_to_that_projects_streams(store: Store):
    # A standalone MongoDB cannot open change streams, so "auto" falls back to polling there.
    hub = EventHub(lambda: store.events, mode="auto")
    mine, also_mine, other = hub.subscribe("proj_a"), hub.subscribe("proj_a"), hub.subscribe("proj_b")
    await asyncio.sleep(0.3)
    await events.append(store.db, "proj_a", ["score_runs"])
    got = await asyncio.wait_for(mine.get(), 3)
    assert got == {"project_id": "proj_a", "seq": 1, "topics": ["score_runs"]}
    assert (await asyncio.wait_for(also_mine.get(), 3))["seq"] == 1
    await asyncio.sleep(1.2)  # several more polls over the same window: no repeats
    assert mine.empty() and other.empty()
    assert hub.watching in ("poll", "change_stream")
    hub.unsubscribe("proj_a", mine)
    hub.unsubscribe("proj_a", also_mine)
    hub.unsubscribe("proj_b", other)
    assert hub.subscriber_count() == 0
    await hub.stop()


async def test_hub_polls_when_told_to(store: Store):
    hub = EventHub(lambda: store.events, mode="poll")
    q = hub.subscribe("proj_a")
    await asyncio.sleep(0.1)
    await events.append(store.db, "proj_a", ["jobs"])
    assert (await asyncio.wait_for(q.get(), 3))["seq"] == 1 and hub.watching == "poll"
    await hub.stop()


async def test_a_stream_that_falls_far_behind_is_told_to_reset(store: Store):
    hub = EventHub(lambda: store.events, mode="poll")
    q = hub.subscribe("proj_a")
    for i in range(1, 400):
        hub.publish({"project_id": "proj_a", "seq": i, "topics": ["score_runs"]})
    items = [q.get_nowait() for _ in range(q.qsize())]
    assert RESET in items and len(items) < 300
    await hub.stop()


# ---- the stream ---------------------------------------------------------------- #


# A stream that ends by itself ends after this long. The replay tests rely on that end to show nothing else follows.
STREAM_SECONDS = 1.2
# A live-delivery test hangs up as soon as the change it waits for is sent, so its stream may wait this long. Only a
# failing test waits it out. The live change goes through the hub's poll (0.5 s apart), and on a busy machine (a
# full coverage run beside other agents' checks) that took longer than STREAM_SECONDS, which failed the test.
LIVE_LIMIT_SECONDS = 30.0


class Wire:
    """What the in-memory app sends on a stream, seen as it is sent, and a way for a test to hang up.

    HTTPX buffers an ASGI response until it ends, so a test cannot read a stream as it arrives. This sits between
    the app and HTTPX instead. `hello` is set once the stream's first event has gone out, so a test can append a
    live change knowing the stream already read the log. After `hang_up_after(frame)`, the stream may last up to
    LIVE_LIMIT_SECONDS, and once `frame` has been sent the client reports itself gone, which ends the stream there.
    A test's assertions therefore do not depend on how fast the hub polls.
    """

    def __init__(self) -> None:
        self.hello = asyncio.Event()
        self.until: bytes | None = None
        self.enough = asyncio.Event()

    def hang_up_after(self, frame: bytes) -> None:
        """End the next stream once its body contains `frame`, instead of at the short lifetime."""
        self.until = frame

    def stream_seconds(self) -> float:
        """The lifetime the route gives the next stream."""
        return STREAM_SECONDS if self.until is None else LIVE_LIMIT_SECONDS


@pytest.fixture
def wire() -> Wire:
    """The frames the test's streams send, observed before HTTPX buffers them."""
    return Wire()


@pytest.fixture
async def client(store: Store, project: Project, monkeypatch: pytest.MonkeyPatch, wire: Wire):
    """The app in memory, signed in as the test project's member, with a short stream lifetime."""
    settings = Settings(events_stream_seconds=STREAM_SECONDS, cors_origins=[APP_ORIGIN])
    # create_app reads the settings directly for its CORS middleware, so the module's getter is replaced as well as
    # the route dependency.
    monkeypatch.setattr(app_module, "get_settings", lambda: settings)
    app = create_app()
    app.state.hub = EventHub(lambda: store.events, mode="poll")
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[current_user] = lambda: User(user_id=USER_ID, email="t@example.com")
    # Asked per request, so a test that hangs up itself gets the long lifetime (Wire).
    app.dependency_overrides[get_settings] = lambda: settings.model_copy(
        update={"events_stream_seconds": wire.stream_seconds()}
    )

    async def observed(scope, receive, send):
        sent = b""
        finished = False
        request_read = False

        async def forward(message):
            nonlocal sent, finished
            await send(message)
            if message["type"] == "http.response.body":
                sent += message.get("body", b"")
                finished = not message.get("more_body", False)
            if b"event: hello" in sent:
                wire.hello.set()
            if wire.until is not None and wire.until in sent:
                wire.enough.set()

        async def listen():
            # The request itself comes from HTTPX. After it, the app only listens for the client leaving: report
            # that once the test has seen enough. The stream's own end cancels this wait.
            nonlocal request_read
            if not request_read:
                message = await receive()
                request_read = message["type"] != "http.request" or not message.get("more_body", False)
                return message
            await wire.enough.wait()
            return {"type": "http.disconnect"}

        await app(scope, listen, forward)
        # A stream cut short by the hang-up never sends its last body message; HTTPX needs one to finish.
        if not finished:
            await send({"type": "http.response.body", "body": b"", "more_body": False})

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=observed), base_url="http://test") as c:
        yield c
    await app.state.hub.stop()


async def stream(client: httpx.AsyncClient, project_id: str = PROJECT_ID, last: int | None = None) -> list:
    headers = {"Last-Event-ID": str(last)} if last is not None else {}
    r = await client.get(f"/api/projects/{project_id}/events", headers=headers)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/event-stream")
    return parse(r.text)


@pytest.mark.slow
async def test_a_fresh_stream_says_hello_then_delivers_live_changes(client, store: Store, wire: Wire):
    await events.append(store.db, PROJECT_ID, ["jobs"])
    wire.hang_up_after(b"id: 2\nevent: change")

    async def later():
        await asyncio.wait_for(wire.hello.wait(), timeout=10)
        await events.append(store.db, PROJECT_ID, ["jobs", "score_runs"])

    task = asyncio.create_task(later())
    got = await stream(client)
    await task
    assert got[0] == ("hello", {"seq": 1}, "1")
    assert ("change", {"seq": 2, "topics": ["jobs", "score_runs"]}, "2") in got
    assert all(kind != "reset" for kind, _, _ in got)


@pytest.mark.slow
async def test_a_reconnect_replays_what_it_missed(client, store: Store):
    for topics in (["jobs"], ["scoring_evidence"], ["score_runs"]):
        await events.append(store.db, PROJECT_ID, topics)
    got = await stream(client, last=1)
    assert [(k, d["seq"]) for k, d, _ in got] == [("hello", 3), ("change", 2), ("change", 3)]
    assert await stream(client, last=3) == [("hello", {"seq": 3}, "3")]


@pytest.mark.slow
async def test_a_reconnect_ahead_of_the_log_gets_a_reset_and_then_new_changes(client, store: Store, wire: Wire):
    """A client remembering a later number than the log holds (the project's events were reset) starts over.

    Without the reset it would keep its old number and skip every new change up to it.
    """
    await events.append(store.db, PROJECT_ID, ["jobs"])
    wire.hang_up_after(b"id: 2\nevent: change")

    async def later():
        await asyncio.wait_for(wire.hello.wait(), timeout=10)
        await events.append(store.db, PROJECT_ID, ["score_runs"])

    task = asyncio.create_task(later())
    got = await stream(client, last=50)
    await task
    kinds = [(k, d["seq"]) for k, d, _ in got if k != "ping"]
    assert kinds[:2] == [("hello", 1), ("reset", 1)], f"a client ahead of the log must be reset to it, got {kinds}"
    assert ("change", 2) in kinds, f"a change after the reset must reach the client, got {kinds}"


@pytest.mark.slow
async def test_a_reconnect_too_far_behind_gets_a_reset(client, store: Store):
    for _ in range(205):
        await events.append(store.db, PROJECT_ID, ["score_runs"])
    got = await stream(client, last=2)
    assert [k for k, _, _ in got] == ["hello", "reset"]
    assert got[1][1] == {"seq": 205}


async def test_streams_are_only_for_members_of_the_projects_organization(client, store: Store):
    """A project in a workspace the caller does not belong to answers 404, as if it did not exist."""
    private = Project(id="proj_private", workspace_id="workspace_other", name="P", created_by="someone_else")
    await store.projects.insert(private.scope.workspace, private)
    r = await client.get("/api/projects/proj_private/events")
    assert r.status_code == 404, f"expected 404 for another workspace's project, got {r.status_code}"


async def test_only_the_app_may_open_streams_cross_origin(client):
    async def preflight(origin):
        return await client.options(
            f"/api/projects/{PROJECT_ID}/events",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization,last-event-id",
            },
        )

    ok = await preflight(APP_ORIGIN)
    assert ok.status_code == 200 and ok.headers["access-control-allow-origin"] == APP_ORIGIN
    assert "access-control-allow-origin" not in (await preflight("https://evil.example")).headers


async def test_config_names_the_stream_origin(store):
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(events_origin="https://run.example")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get("/api/config")).json()["events_origin"] == "https://run.example"


async def test_feed_pages_through_an_identical_timestamp(store):
    stamp = now()
    await store.db["events"].insert_many(
        [{"_id": str(seq), "at": stamp, "seq": seq, "project_id": "proj_pages", "topics": ["jobs"]} for seq in range(5)]
    )
    rows = [event async for event in store.events.recent(stamp, page_size=2)]
    assert [event["seq"] for event in rows] == list(range(5))
