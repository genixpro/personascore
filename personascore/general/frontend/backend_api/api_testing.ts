/**
 * A stand-in for the API in component tests: replaces the global `fetch` with answers the test gives per route and
 * records every request, so a test can check what a screen asked for and sent. Nothing leaves the process.
 * Helpers only, no tests of its own.
 */
import { afterEach, vi } from "vitest";

/** One request a screen made. */
export interface ApiCall {
  /** Upper case, e.g. "POST". */
  method: string;
  /** As requested, e.g. "/api/workspaces/workspace_1/projects". */
  path: string;
  /** The JSON body, parsed; undefined when the request had none. */
  body: unknown;
  /** The Authorization header's value; null when the request was not signed in. */
  authorization: string | null;
}

/** A JSON answer, as the API sends one. */
export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/** A failed answer in the API's error shape, `{ "detail": ... }`. */
export function failure(status: number, detail: string): Response {
  return json({ detail }, status);
}

// The stub is global state: remove it after each test, so one test's answers never reach the next.
afterEach(() => vi.unstubAllGlobals());

/**
 * Answer requests from `routes`, keyed by method and path ("GET /api/me"). Each answer is a function, called per
 * request, because a Response body can be read only once. Returns the recorded calls.
 *
 * A request with no answer gets a 404 whose detail names it, so a missing route shows up in the failing test's
 * output. The exception is a live event stream (`…/events`): it is left pending, like a connection that never
 * answers, so screens that follow one render without each test having to script a stream.
 */
export function fakeApi(routes: Record<string, (call: ApiCall) => Response | Promise<Response>>) {
  const calls: ApiCall[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>((input, init) => {
      const path = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const method = (init?.method ?? "GET").toUpperCase();
      // The client only ever sends JSON text (client.ts); anything else has no body worth recording.
      const body: unknown = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
      const call = { method, path, body, authorization: new Headers(init?.headers).get("Authorization") };
      calls.push(call);
      const route = routes[`${method} ${path}`];
      if (route) return Promise.resolve(route(call));
      if (path.endsWith("/events")) return new Promise<Response>(() => {});
      return Promise.resolve(failure(404, `No fake answer for ${method} ${path}`));
    }),
  );
  return {
    calls,
    /** The recorded requests with this method and path, in the order they were made. */
    sent: (method: string, path: string) => calls.filter((c) => c.method === method && c.path === path),
  };
}
