/**
 * Live updates for one project: follows GET /api/projects/:id/events and marks queries stale as
 * notices arrive. The rules live in liveEvents.ts; this file is the plumbing.
 *
 * - The stream closes itself after about 50 seconds (`events_stream_seconds` in the backend's config.py, see
 *   personascore/general/backend/api/events.py); it is reopened at once with Last-Event-ID, so anything in between
 *   is replayed by the server.
 * - A hidden tab closes its stream (fetch-event-source's default) and reopens it when shown,
 *   which keeps idle tabs from holding server connections.
 * - Every (re)connect asks the auth layer for a token, so an expired one is never reused.
 * - Errors back off with jitter, so a deploy does not bring every browser back at once.
 * - While the stream is not working, `live` is false and pages fall back to polling.
 */
import { EventStreamContentType, fetchEventSource } from "@microsoft/fetch-event-source";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ActionBatcher, SeqTracker, matchesAction, parseMessage, type LiveAction } from "./liveEvents";
import { authHeaders, keys, reportUnauthorized } from "./client";
import type { ConfigOut } from "./types";

// Thrown inside the library's callbacks so `onerror` can tell why the stream stopped: the server's planned close
// (reconnect at once) or a refusal that retrying cannot fix (give up).
class StreamEnded extends Error {}
class StreamRefused extends Error {}

/** Delay before reconnecting: quick after a normal close, exponential with jitter after errors. */
export function retryDelay(failures: number): number {
  // A planned close: reconnect within a second, still spread so streams that ended together do not reopen together.
  if (failures === 0) return 200 + Math.random() * 800;
  // 1 s, 2 s, 4 s ... capped at 30 s; then a random delay in the upper half of that ("equal jitter"), so the wait
  // never collapses to zero but browsers still spread out.
  const cap = Math.min(30_000, 1000 * 2 ** (failures - 1));
  return cap / 2 + Math.random() * (cap / 2);
}

/** Marks stale the queries each action names; TanStack Query refetches the ones on screen. */
function apply(qc: QueryClient, projectId: string, actions: LiveAction[], openedAt: number): void {
  for (const action of actions) {
    void qc.invalidateQueries({ predicate: matchesAction(action, projectId, openedAt) });
  }
}

/**
 * Opens the stream with a fresh sign-in token, resuming after `last` (the tracker's number, not
 * the library's: the library would also resume after a hello whose replay never arrived).
 */
async function liveFetch(
  input: RequestInfo | URL,
  init: RequestInit | undefined,
  last: number | null,
): Promise<Response> {
  // The library passes its headers as a plain object. A token is fetched per (re)connect, so it is never stale.
  const headers: Record<string, string> = { ...(init?.headers as Record<string, string>), ...(await authHeaders()) };
  // The library adds its own `last-event-id` (lower case) from the last id it saw; replace it with the tracker's.
  delete headers["last-event-id"];
  if (last !== null) headers["Last-Event-ID"] = String(last);
  return fetch(input, { ...init, headers });
}

/** Follows the project's event stream while mounted. Returns whether the stream is working. */
export function useProjectEvents(projectId: string): boolean {
  const qc = useQueryClient();
  const [live, setLive] = useState(false);

  useEffect(() => {
    if (!projectId || qc.getQueryData<ConfigOut>(keys.config)?.agent_session) return; // no project in the URL yet: nothing to follow
    // Everything below is per project and per mount: a new project id tears this stream down and opens a fresh one.
    const ctrl = new AbortController();
    const tracker = new SeqTracker();
    // When the first stream opened. The first "sync" refetches only queries older than this; reconnects keep it.
    let openedAt = 0;
    let failures = 0; // consecutive failed connections; reset by a successful open
    const batcher = new ActionBatcher((actions) => apply(qc, projectId, actions, openedAt));

    // A hosting proxy may hold streamed responses back, so in the cloud the stream can go to the API's own
    // address directly (the server allows this origin); the config names it, and null means this same address.
    const origin = qc.getQueryData<ConfigOut>(keys.config)?.events_origin ?? "";
    fetchEventSource(`${origin}/api/projects/${encodeURIComponent(projectId)}/events`, {
      signal: ctrl.signal,
      fetch: (input, init) => liveFetch(input, init, tracker.last),
      openWhenHidden: false, // close while the tab is hidden; reopen when it is shown (see the module docstring)
      // The library's onopen returns a promise; `async` makes the refusals thrown below rejections of it.
      // oxlint-disable-next-line eslint/require-await, typescript/require-await -- see the comment above
      async onopen(res) {
        const type = res.headers.get("content-type") ?? "";
        if (res.ok && type.startsWith(EventStreamContentType)) {
          if (openedAt === 0) openedAt = Date.now();
          failures = 0;
          return;
        }
        if (res.status === 401) reportUnauthorized();
        // Signed out, no access or no such project: retrying will not help.
        if (res.status === 401 || res.status === 403 || res.status === 404) throw new StreamRefused();
        throw new Error(`event stream answered ${res.status}`);
      },
      onmessage(msg) {
        const parsed = parseMessage(msg.event, msg.data);
        if (!parsed) return; // malformed or from a newer server: ignore rather than drop the stream
        // Live only once the server has said hello: an open response alone does not prove events will flow.
        if (parsed.kind === "hello") setLive(true);
        batcher.push(tracker.apply(parsed));
      },
      onclose() {
        throw new StreamEnded(); // the server ends every stream on purpose: reconnect
      },
      onerror(err) {
        if (err instanceof StreamRefused) throw err; // stops for good; pages keep polling
        if (!(err instanceof StreamEnded)) {
          failures += 1;
          // One failed reconnect is often a blip (a deploy, a network change); pages fall back to polling only
          // after a second.
          if (failures >= 2) setLive(false);
        }
        // Returning a number tells the library to retry after that many milliseconds.
        return retryDelay(err instanceof StreamEnded ? 0 : failures);
      },
    }).catch(() => setLive(false)); // rejected once an error is rethrown (a refusal): stay off, pages poll

    return () => {
      ctrl.abort();
      batcher.cancel(); // a refetch queued for this project must not fire after leaving it
      setLive(false); // the next project starts not live until its own hello
    };
  }, [projectId, qc]);

  return live;
}
