// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The live event stream hook (useProjectEvents in live.ts), driven through a stubbed `fetch` that hands out event
 * streams the test writes to: when the project counts as live, how notices mark queries stale, how the stream
 * reconnects after the server's planned close and after errors, when it gives up for good, and that leaving a
 * project closes its stream. Timers are faked and Math.random fixed, so every reconnect delay is known exactly.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import { createElement, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { configureAuth, keys } from "./client";
import { useProjectEvents } from "./live";

/** One event stream the server is sending: the test writes notices to it and ends it. */
interface Stream {
  response: Response;
  send: (event: string, data: unknown, id?: number) => void;
  close: () => void;
}

/** A 200 text/event-stream response whose body the test writes in the server-sent events wire format. */
function openStream(): Stream {
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      controller = c;
    },
  });
  const encoder = new TextEncoder();
  return {
    response: new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } }),
    send: (event, data, id) =>
      controller.enqueue(
        encoder.encode(`${id !== undefined ? `id: ${id}\n` : ""}event: ${event}\ndata: ${JSON.stringify(data)}\n\n`),
      ),
    close: () => controller.close(),
  };
}

/** A refusal or failure, as the API sends one. */
const status = (code: number) =>
  new Response(JSON.stringify({ detail: "no" }), { status: code, headers: { "Content-Type": "application/json" } });

/** Every request the hook made: its URL and headers, and the signal that aborts it. */
interface Call {
  url: string;
  headers: Record<string, string>;
  signal: AbortSignal | null | undefined;
}

let calls: Call[] = [];
// The answers to give, in order; a request beyond them waits for ever (a connection that never answers).
let answers: Array<() => Response> = [];

beforeEach(() => {
  calls = [];
  answers = [];
  // Only the timers: the stream's body is read through promises, which advanceTimersByTimeAsync flushes in between.
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  // Fixed jitter: a planned close reconnects after 200 ms, the first failure after 500 ms, the second after 1000 ms.
  vi.spyOn(Math, "random").mockReturnValue(0);
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>((input, init) => {
      calls.push({
        url: typeof input === "string" ? input : input instanceof URL ? input.href : input.url,
        headers: { ...(init?.headers as Record<string, string>) },
        signal: init?.signal,
      });
      const next = answers.shift();
      return next ? Promise.resolve(next()) : new Promise<Response>(() => {});
    }),
  );
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  // Back to unsigned requests, as before the auth layer configures the client.
  configureAuth(() => Promise.resolve(null));
});

/** Lets pending promises settle and `ms` of fake time pass, inside act so React applies the state they set. */
const pass = (ms = 0) => act(() => vi.advanceTimersByTimeAsync(ms));

/** Mounts the hook for `projectId` with a fresh query client; `rerender` follows another project. */
function follow(projectId: string, qc = new QueryClient()) {
  const wrapper = ({ children }: { children: ReactNode }) =>
    createElement(QueryClientProvider, { client: qc }, children);
  const hook = renderHook(({ id }: { id: string }) => useProjectEvents(id), {
    wrapper,
    initialProps: { id: projectId },
  });
  return { ...hook, qc };
}

describe("useProjectEvents", () => {
  it("counts as live only once the server has said hello, not when the response opens", async () => {
    const stream = openStream();
    answers.push(() => stream.response);
    const { result } = follow("p1");
    await pass();
    expect(calls[0]?.url, "the hook opens the project's event stream").toBe("/api/projects/p1/events");
    expect(result.current, "an open response alone does not prove notices will flow").toBe(false);
    stream.send("hello", { seq: 0 }, 0);
    await pass();
    expect(result.current, "after the server's hello the project is live and pages stop polling").toBe(true);
  });

  it("marks stale the queries a change notice names, and only those", async () => {
    const stream = openStream();
    answers.push(() => stream.response);
    const qc = new QueryClient();
    // Fetched after the stream opened (updatedAt in the future), so the first contact's sync leaves them alone.
    const later = { updatedAt: Date.now() + 60_000 };
    qc.setQueryData(keys.project("p1"), {}, later);
    qc.setQueryData(keys.project("p2"), {}, later);
    follow("p1", qc);
    await pass();
    stream.send("hello", { seq: 0 }, 0);
    stream.send("change", { seq: 1, topics: ["project"] }, 1);
    // Notices are batched for 250 ms, so a burst becomes one round of refetches.
    await pass(300);
    expect(
      qc.getQueryState(keys.project("p1"))?.isInvalidated,
      "a project notice makes the followed project stale",
    ).toBe(true);
    expect(
      qc.getQueryState(keys.project("p2"))?.isInvalidated,
      "a notice on one project's stream leaves another project fresh",
    ).toBe(false);
  });

  it("reopens soon after the server's planned close, resuming after the last notice with a fresh token", async () => {
    let tokens = 0;
    configureAuth(() => Promise.resolve(`token-${++tokens}`));
    const first = openStream();
    const second = openStream();
    answers.push(
      () => first.response,
      () => second.response,
    );
    const { result } = follow("p1");
    await pass();
    first.send("hello", { seq: 3 }, 3);
    first.send("change", { seq: 4, topics: ["project"] }, 4);
    first.close();
    await pass(200);
    expect(calls, "the stream is reopened within the planned-close delay").toHaveLength(2);
    expect(calls[1].headers["Last-Event-ID"], "the server is asked to replay what came after notice 4").toBe("4");
    expect(calls[1].headers["last-event-id"], "the library's own resume header is replaced, not sent too").toBe(
      undefined,
    );
    expect(calls[0].headers.Authorization).toBe("Bearer token-1");
    expect(calls[1].headers.Authorization, "every reconnect asks for a token, so a stale one is not reused").toBe(
      "Bearer token-2",
    );
    expect(result.current, "a planned close does not end the live state").toBe(true);
  });

  it("stays live through one failed reconnect and falls back to polling after a second", async () => {
    const first = openStream();
    const last = openStream();
    answers.push(
      () => first.response,
      () => status(503),
      () => status(503),
      () => last.response,
    );
    const { result } = follow("p1");
    await pass();
    first.send("hello", { seq: 0 }, 0);
    first.close();
    await pass(200);
    expect(calls, "reconnected once after the close").toHaveLength(2);
    expect(result.current, "one failed reconnect is treated as a blip").toBe(true);
    await pass(500);
    expect(calls, "retried after the first failure's back-off").toHaveLength(3);
    expect(result.current, "after a second failure pages fall back to polling").toBe(false);
    await pass(1000);
    last.send("hello", { seq: 0 }, 0);
    await pass();
    expect(calls, "kept retrying with a longer back-off").toHaveLength(4);
    expect(result.current, "live again once a reconnect is greeted").toBe(true);
  });

  it.each([401, 403, 404])("gives up for good when the stream is refused with %i", async (code) => {
    answers.push(() => status(code));
    const { result } = follow("p1");
    await pass(60_000);
    expect(calls, `a ${code} cannot be fixed by retrying, so the stream is not reopened`).toHaveLength(1);
    expect(result.current, "the project is not live; pages keep polling").toBe(false);
  });

  it("reports a rejected sign-in, as every other request does", async () => {
    const unauthorized = vi.fn<() => void>();
    configureAuth(() => Promise.resolve("expired"), unauthorized);
    answers.push(() => status(401));
    follow("p1");
    await pass();
    expect(unauthorized, "a 401 on the stream ends the session through the auth layer").toHaveBeenCalledOnce();
  });

  it("opens the stream at the events origin the config names", async () => {
    const qc = new QueryClient();
    qc.setQueryData(keys.config, { events_origin: "https://events.example" });
    follow("p1", qc);
    await pass();
    expect(calls[0]?.url, "in the cloud the stream bypasses the hosting proxy").toBe(
      "https://events.example/api/projects/p1/events",
    );
  });

  it("opens nothing while there is no project id", async () => {
    const { result } = follow("");
    await pass(1000);
    expect(calls, "no request to /projects//events").toHaveLength(0);
    expect(result.current).toBe(false);
  });

  it("closes the stream on leaving a project, drops its queued refetches and starts the next project not live", async () => {
    const stream = openStream();
    answers.push(() => stream.response);
    const qc = new QueryClient();
    qc.setQueryData(keys.project("p1"), {}, { updatedAt: Date.now() + 60_000 });
    const { result, rerender } = follow("p1", qc);
    await pass();
    stream.send("hello", { seq: 0 }, 0);
    stream.send("change", { seq: 1, topics: ["project"] }, 1);
    await pass();
    expect(result.current).toBe(true);
    // Leave before the 250 ms batch fires.
    rerender({ id: "p2" });
    await pass(1000);
    expect(calls[0].signal?.aborted, "the first project's stream was closed").toBe(true);
    expect(
      qc.getQueryState(keys.project("p1"))?.isInvalidated,
      "a refetch queued for the project just left does not fire",
    ).toBe(false);
    expect(calls[1]?.url, "the next project's stream opens").toBe("/api/projects/p2/events");
    expect(result.current, "the next project is not live until its own hello").toBe(false);
  });
});
