# pyright: strict
"""GET /api/projects/{id}/events: a server-sent event stream of "this changed" notices for one project.

The stream sends three kinds of message, each with the project's sequence number:

  hello   {"seq": n}                      on connect: the latest number now
  change  {"seq": n, "topics": [...]}     something changed; refetch these topics
  reset   {"seq": n}                      too much was missed; refetch the whole project

A stream lasts about `events_stream_seconds` and then ends, and the browser reconnects with
`Last-Event-ID`. Short streams keep within the hosting proxy's request limit, pick up a fresh
sign-in token each time and spread load across instances. Events missed between two streams
are replayed from the log.
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from collections.abc import AsyncGenerator, AsyncIterator

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import StreamingResponse

from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.events.hub import RESET, EventHub
from personascore.general.backend.events.log import EventDoc
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.general.backend.tenancy.scope import load_project

router = APIRouter(prefix="/api")

# A comment line after 15 s of silence keeps proxies and load balancers from closing an idle stream as dead.
HEARTBEAT_SECONDS = 15
REPLAY_MAX = 200  # beyond this many missed events, a full refetch is cheaper than replaying


def get_hub(request: Request) -> EventHub:
    """The process's event hub, created in `create_app` and kept on `app.state`."""
    return request.app.state.hub


def _message(kind: str, data: EventDoc, seq: int | None = None) -> str:
    """One server-sent event in the wire format (https://html.spec.whatwg.org/multipage/server-sent-events.html).

    The `id:` line carries the sequence number so the client can resume from it with Last-Event-ID. Compact JSON
    keeps each `data:` on one line, which the format requires (a newline would start a new field).
    """
    head = f"id: {seq}\n" if seq is not None else ""
    return f"{head}event: {kind}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


# Left out of the OpenAPI schema: it is not JSON, so there is no response model to generate TypeScript types from.
async def _backlog(store: Store, project_id: str, after: int | None, latest: int) -> list[EventDoc] | None:
    """What a stream replays to a client that last saw `after`, when the project's latest event is `latest`.

    [] when there is nothing to replay (a fresh connection, or a client already at `latest`), the missed events when
    they can be replayed, and None when only a reset will do.
    """
    if after is None or after == latest:
        return []
    # A client ahead of the log remembers numbers from before the project's events were reset (a database reset or
    # reseed). Its number means nothing now, and keeping it would skip every new change up to it: reset it.
    if after > latest or latest - after > REPLAY_MAX:
        return None
    backlog = await store.events.since(project_id, after, REPLAY_MAX)
    # The log no longer reaches back that far.
    if not backlog or backlog[0]["seq"] != after + 1:
        return None
    return backlog


@router.get("/projects/{project_id}/events", include_in_schema=False)
async def project_events(
    project: Project = Depends(load_project),
    store: Store = Depends(get_store),
    hub: EventHub = Depends(get_hub),
    settings: Settings = Depends(get_settings),
    last_event_id: str | None = Header(default=None),
    *,
    user: User = Depends(current_user),
) -> StreamingResponse:
    """Stream change notices for one project until the stream's lifetime ends. Access is checked by `load_project`."""
    project_id = project.id
    # Last-Event-ID is whatever the client sent back; anything that is not a plain sequence number is treated as a
    # fresh connection rather than an error.
    after = int(last_event_id) if last_event_id and last_event_id.isdigit() else None

    # Subscribe before reading the log, so nothing written in between is lost. Duplicates
    # from the overlap are skipped by sequence number below.
    queue = hub.subscribe(project_id)
    try:
        latest = await store.events.latest_seq(project_id)
        backlog = await _backlog(store, project_id, after, latest)
    # BaseException, not Exception: a cancelled request must also give its queue back, or the hub would keep
    # filling a queue nobody reads.
    except BaseException:
        hub.unsubscribe(project_id, queue)
        raise

    # Spread reconnects so a deploy does not bring every browser back in the same second.
    lifetime = settings.events_stream_seconds * random.uniform(0.85, 1.0)  # noqa: S311  # jitter, not security

    async def body() -> AsyncGenerator[str]:
        """The stream itself. The `finally` unsubscribes however it ends: deadline, client gone or error."""
        try:
            # The SSE reconnection delay for clients that honour the field; live.ts computes its own back-off.
            yield "retry: 2000\n\n"
            yield _message("hello", {"seq": latest}, latest)
            # `sent` is the highest sequence number the client now has. Hub events at or below it are duplicates of
            # the replay (we subscribed before reading the log) and are skipped.
            sent = latest if after is None else after
            # Too far behind to replay: one reset brings the client up to `latest` instead.
            if backlog is None:
                yield _message("reset", {"seq": latest}, latest)
                sent = latest
            else:
                for ev in backlog:
                    yield _message("change", {"seq": ev["seq"], "topics": ev["topics"]}, ev["seq"])
                    sent = ev["seq"]
            # monotonic, not wall time, so a clock change cannot stretch or cut the stream. The wait below is capped
            # at the time left, so the stream ends on time even when nothing happens.
            deadline = time.monotonic() + lifetime
            while (remaining := deadline - time.monotonic()) > 0:
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=min(HEARTBEAT_SECONDS, remaining))
                except TimeoutError:
                    # A line starting with ":" is an SSE comment: clients ignore it, but it keeps the connection busy.
                    yield ": ping\n\n"
                    continue
                # The hub dropped this stream's backlog because it fell too far behind (hub.py, QUEUE_SIZE). Tell the
                # client to refetch everything, at the sequence number as of now.
                if ev is RESET:
                    now_seq = await store.events.latest_seq(project_id)
                    yield _message("reset", {"seq": now_seq}, now_seq)
                    sent = now_seq
                    continue
                # Already sent in the replay or covered by a reset.
                if ev["seq"] <= sent:
                    continue
                yield _message("change", {"seq": ev["seq"], "topics": ev["topics"]}, ev["seq"])
                sent = ev["seq"]
        finally:
            hub.unsubscribe(project_id, queue)

    return StreamingResponse(
        _authorized_body(body(), project, user, store),
        media_type="text/event-stream",
        headers={
            # no-transform stops proxies from compressing (and so buffering) the stream; X-Accel-Buffering: no is
            # the nginx-style header that asks a proxy to pass each event through as it is written.
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


async def _authorized_body(stream: AsyncGenerator[str], project: Project, user: User, store: Store) -> AsyncIterator[str]:
    """Recheck the caller's membership after each wait, immediately before yielding an event.

    `load_project` checked it when the stream opened, but a stream lives for most of a minute: a member removed
    from the workspace meanwhile must stop receiving its projects' events at once, not at the next reconnect.
    """
    try:
        async for message in stream:
            if await store.memberships.get(project.workspace_id, user.user_id) is None:
                return
            yield message
    finally:
        await stream.aclose()
