// @module-tag unit
/**
 * The API client against a stubbed `fetch`: what it sends (paths, sign-in header, bodies) and how it turns failed
 * answers into plain-language errors. No request leaves the process.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, authHeaders, configureAuth, errorMessage, keys, reportUnauthorized } from "./client";

/** A stubbed fetch that answers every request with `res`, recording what was asked. */
function answer(res: () => Response) {
  const fetchMock = vi.fn<(url: string, init: RequestInit) => Promise<Response>>(() => Promise.resolve(res()));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** The headers of the `n`th recorded request, as a plain record. */
function headersOf(fetchMock: ReturnType<typeof answer>, n = 0): Record<string, string> {
  return fetchMock.mock.calls[n][1].headers as Record<string, string>;
}

beforeEach(() => {
  configureAuth(() => Promise.resolve("tok-1"));
});
afterEach(() => {
  vi.unstubAllGlobals();
  // Back to unsigned requests, as before the auth layer configures the client.
  configureAuth(() => Promise.resolve(null));
});

describe("api requests", () => {
  it("signs every request in with the current ID token", async () => {
    const fetchMock = answer(() => json({ user_id: "u1", email: null, name: null, workspaces: [] }));
    await api.me();
    expect(fetchMock.mock.calls[0][0], "requests go to the API under /api").toBe("/api/me");
    expect(headersOf(fetchMock).Authorization, "the token from the auth layer is sent").toBe("Bearer tok-1");
  });

  it("asks for a fresh token on every request, so a refreshed one is used at once", async () => {
    let tokens = 0;
    configureAuth(() => Promise.resolve(`tok-${++tokens}`));
    const fetchMock = answer(() => json([]));
    await api.projects("workspace_1");
    await api.projects("workspace_1");
    expect(headersOf(fetchMock, 1).Authorization, "the second request carries the second token").toBe("Bearer tok-2");
  });

  it("sends no Authorization header while there is no token, as in dev mode", async () => {
    configureAuth(() => Promise.resolve(null));
    const fetchMock = answer(() => json([]));
    await api.projects("workspace_1");
    expect(headersOf(fetchMock).Authorization, "no token, no header").toBeUndefined();
    expect(await authHeaders(), "the event stream's headers are unsigned too").toEqual({});
  });

  it("sends the config request without a token, so the app can start before sign-in", async () => {
    const fetchMock = answer(() => json({}));
    await api.config();
    expect(fetchMock.mock.calls[0][0], "the config's route").toBe("/api/config");
    expect(headersOf(fetchMock).Authorization, "/config is anonymous").toBeUndefined();
  });

  it("creates a project by posting its JSON body to the workspace", async () => {
    const fetchMock = answer(() => json({ id: "proj_1" }, 201));
    const created = await api.createProject("workspace_1", { name: "N", product: { url: null, description: "B" } });
    const init = fetchMock.mock.calls[0][1];
    expect(fetchMock.mock.calls[0][0], "the workspace's projects route").toBe("/api/workspaces/workspace_1/projects");
    expect(init.method, "creating is a POST").toBe("POST");
    expect(headersOf(fetchMock)["Content-Type"], "the body is declared as JSON").toBe("application/json");
    expect(JSON.parse(init.body as string), "the body is the project as given").toEqual({
      name: "N",
      product: { url: null, description: "B" },
    });
    expect(created.id, "the 201 answer's body is the new project").toBe("proj_1");
  });

  it("escapes ids in paths, so an odd id cannot change which route is called", async () => {
    const fetchMock = answer(() => json([]));
    await api.projects("workspace/1");
    await api.project("proj?x");
    await api.scoreRun("proj/1", "run?x");
    expect(
      fetchMock.mock.calls.map(([url]) => url),
      "each id stays one path segment",
    ).toEqual([
      "/api/workspaces/workspace%2F1/projects",
      "/api/projects/proj%3Fx",
      "/api/projects/proj%2F1/score-runs/run%3Fx",
    ]);
  });

  it("asks for a project's personas and scoring runs under the project's own address", async () => {
    const fetchMock = answer(() => json([]));
    await api.personas("proj_1");
    await api.scoreRuns("proj_1");
    await api.scoreRun("proj_1", "run_1");
    expect(
      fetchMock.mock.calls.map(([url, init]) => `${init.method} ${url}`),
      "three reads, each inside the project",
    ).toEqual([
      "GET /api/projects/proj_1/personas",
      "GET /api/projects/proj_1/score-runs",
      "GET /api/projects/proj_1/score-runs/run_1",
    ]);
  });

  it("asks for one scorecard's runs with the card's id as an escaped query", async () => {
    const fetchMock = answer(() => json([]));
    await api.scorecardRuns("proj_1", "scl&1");
    expect(
      fetchMock.mock.calls.map(([url]) => url),
      "the card is a query value, not a path",
    ).toEqual(["/api/projects/proj_1/score-runs?scorecard_id=scl%261"]);
  });

  it("posts a new scoring run as JSON to the project", async () => {
    const fetchMock = answer(() => json({ id: "made_1" }, 201));
    await api.createScoreRun("proj_1", {
      scoring_input: { kind: "web", url: null },
      scorecard_revision_ids: ["card_1"],
    });
    expect(
      fetchMock.mock.calls.map(([url, init]) => [init.method, url, JSON.parse(init.body as string)]),
      "the body is sent as given; a null address means the project's own website",
    ).toEqual([
      [
        "POST",
        "/api/projects/proj_1/score-runs",
        { scoring_input: { kind: "web", url: null }, scorecard_revision_ids: ["card_1"] },
      ],
    ]);
  });

  it("removes a persona with a DELETE and resolves on the empty 204 answer", async () => {
    const fetchMock = answer(() => new Response(null, { status: 204 }));
    const result = await api.deletePersona("proj_1", "pers_1");
    const init = fetchMock.mock.calls[0][1];
    expect(fetchMock.mock.calls[0][0], "the persona's own address").toBe("/api/projects/proj_1/personas/pers_1");
    expect(init.method, "removing is a DELETE").toBe("DELETE");
    expect(init.body, "nothing is sent with it").toBeUndefined();
    expect(headersOf(fetchMock).Authorization, "it is signed in like every other call").toBe("Bearer tok-1");
    expect(result, "an answer without a body is not read as JSON").toBeUndefined();
  });

  it("saves, edits and removes a committee under the project's own address", async () => {
    const fetchMock = answer(() => json({}, 200));
    const members = [{ persona_id: "per_1", authoring_weight: 3 }];
    await api.createCommittee("proj_1", { name: "Procurement", members });
    await api.updateCommittee("proj_1", "com_2", { name: "Finance" });
    await api.deleteCommittee("proj_1", "com_1");
    expect(fetchMock.mock.calls.map(([url, init]) => [init.method, url])).toEqual([
      ["POST", "/api/projects/proj_1/committees"],
      ["PATCH", "/api/projects/proj_1/committees/com_2"],
      ["DELETE", "/api/projects/proj_1/committees/com_1"],
    ]);
    expect(JSON.parse(fetchMock.mock.calls[1][1].body as string), "an edit sends only what changed").toEqual({
      name: "Finance",
    });
  });

  it("asks for one persona, with its research, at the persona's own address", async () => {
    const fetchMock = answer(() => json({ id: "pers_1", research: null }));
    const persona = await api.persona("proj_1", "pers/1");
    expect(
      fetchMock.mock.calls.map(([url, init]) => `${init.method} ${url}`),
      "one read inside the project, the id kept to one path segment",
    ).toEqual(["GET /api/projects/proj_1/personas/pers%2F1"]);
    expect(persona.research, "the answer is the persona as sent").toBeNull();
  });

  it("starts a persona's research with a POST that has no body, and hands back the job", async () => {
    const fetchMock = answer(() => json({ id: "job_1", state: "queued" }, 201));
    const job = await api.startResearch("proj_1", "pers_1");
    const init = fetchMock.mock.calls[0][1];
    expect(fetchMock.mock.calls[0][0], "the persona's research route").toBe(
      "/api/projects/proj_1/personas/pers_1/research",
    );
    expect(init.method, "starting is a POST").toBe("POST");
    expect(init.body, "there is nothing to choose, so nothing is sent").toBeUndefined();
    expect(job.state, "the 201 answer's body is the new job").toBe("queued");
  });

  it("hands on the server's reason when research is refused", async () => {
    answer(() => json({ detail: "This persona is already being researched." }, 409));
    const refused = await api.startResearch("proj_1", "pers_1").catch((error: unknown) => error);
    expect(refused, "a 409 is an ApiError").toBeInstanceOf(ApiError);
    expect((refused as ApiError).status, "carrying its status").toBe(409);
    expect((refused as ApiError).detail, "and the sentence written for the user").toBe(
      "This persona is already being researched.",
    );
  });

  it("fetches a capture's PDF as bytes, signed in, since a plain link could not carry the token", async () => {
    const fetchMock = answer(
      () => new Response(new Blob(["%PDF-1.7"]), { status: 200, headers: { "Content-Type": "application/pdf" } }),
    );
    const pdf = await api.scoringEvidencePdf("proj_1", "evd_1");
    expect(fetchMock.mock.calls[0][0], "the capture's PDF route").toBe(
      "/api/projects/proj_1/scoring-evidence/evd_1/pdf",
    );
    expect(headersOf(fetchMock).Authorization, "the token is sent with the request").toBe("Bearer tok-1");
    expect(headersOf(fetchMock).Accept, "a PDF is asked for, with JSON allowed for a refusal").toBe(
      "application/pdf, application/json",
    );
    expect(pdf, "the answer is handed over as a Blob").toBeInstanceOf(Blob);
    expect(await pdf.text(), "holding the bytes the server sent").toBe("%PDF-1.7");
  });
});

describe("query keys", () => {
  it("puts one persona under its project's list of personas, so what marks the list stale marks it too", () => {
    const list = keys.personas("proj_1");
    const one = keys.persona("proj_1", "pers_1");
    expect(one, "the persona's id follows the list's key").toEqual([...list, "pers_1"]);
    expect(keys.committees("proj_1"), "committees go stale with the personas they are made of").toEqual([
      ...list,
      "committees",
    ]);
    expect(keys.scoreRun("proj_1", "run_1"), "as a scoring run follows the list of runs").toEqual([
      ...keys.scoreRuns("proj_1"),
      "run_1",
    ]);
    expect(
      keys.scorecardRuns("proj_1", "scl_1").slice(0, keys.scoreRuns("proj_1").length),
      "a card's history goes stale with the project's runs",
    ).toEqual([...keys.scoreRuns("proj_1")]);
  });
});

describe("api errors", () => {
  it("throws an ApiError with the server's own detail on a 4xx", async () => {
    answer(() => json({ detail: "Name the project." }, 422));
    const failure = await api.createProject("workspace_1", { name: "" }).catch((e: unknown) => e);
    expect(failure, "a failed answer is an ApiError, not a plain Error").toBeInstanceOf(ApiError);
    expect(failure, "the status and the server's sentence are kept").toMatchObject({
      status: 422,
      detail: "Name the project.",
    });
  });

  it("reports a refused call the same way when its answer would have had no body or been a file", async () => {
    answer(() => json({ detail: "That persona was not found." }, 404));
    await expect(
      api.deletePersona("proj_1", "gone"),
      "a failed DELETE carries the server's reason",
    ).rejects.toMatchObject({ status: 404, detail: "That persona was not found." });
    answer(() => json({ detail: "That capture was not found." }, 404));
    await expect(api.scoringEvidencePdf("proj_1", "gone"), "a failed file request does too").rejects.toMatchObject({
      status: 404,
      detail: "That capture was not found.",
    });
  });

  it.each([
    [401, "Your session has ended. Sign in again."],
    [403, "You do not have access to this."],
    [404, "Not found."],
    [502, "The server could not complete this request. Try again shortly."],
    [418, "Request failed (418)."],
  ])("explains a %i without a detail in plain words, never showing a gateway's markup", async (status, text) => {
    answer(() => new Response("<html>Bad gateway</html>", { status }));
    await expect(api.me(), `a ${status} with an HTML body gets the plain fallback`).rejects.toMatchObject({
      status,
      detail: text,
    });
  });

  it("tells the auth layer when the server rejects the sign-in", async () => {
    const unauthorized = vi.fn<() => void>();
    configureAuth(() => Promise.resolve("old"), unauthorized);
    answer(() => json({ detail: "expired" }, 401));
    await expect(api.me(), "the caller still gets the error").rejects.toBeInstanceOf(ApiError);
    expect(unauthorized, "a 401 asks the person to sign in again").toHaveBeenCalledOnce();
    reportUnauthorized();
    expect(unauthorized, "the event stream reports a 401 the same way").toHaveBeenCalledTimes(2);
  });

  it("says the server could not be reached when the network fails", async () => {
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(api.me(), "no response at all is status 0, which the app retries").rejects.toMatchObject({
      status: 0,
      detail: "Could not reach the server. Check your connection and try again.",
    });
  });
});

describe("errorMessage", () => {
  it("prefers the server's detail, then the error's message, then a generic line", () => {
    expect(errorMessage(new ApiError(400, "From the server")), "an ApiError shows its detail").toBe("From the server");
    expect(errorMessage(new Error("Plain")), "another Error shows its message").toBe("Plain");
    expect(errorMessage("thrown string"), "a non-error gets a generic sentence").toBe(
      "Something went wrong. Try again.",
    );
  });
});
