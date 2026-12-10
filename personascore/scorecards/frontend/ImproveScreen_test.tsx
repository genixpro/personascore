// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** The project can turn a completed score into a named goal and reopen its baseline. */
import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { evaluation, runCard, scoreRun, scoreRunDetail } from "./scorecards_testing";
import { scorecardsScreens } from "./screens";

it("starts a named loop using the score the founder came from", async () => {
  const root = "/api/projects/proj_1";
  const loop = { id: "loop_1", goal: "Clarify pricing", baseline: "run_1", outcome: null };
  let saved = false;
  const server = fakeApi({
    [`GET ${root}/score-runs`]: () => json([scoreRun({ id: "run_1" })]),
    [`GET ${root}/loops`]: () => json(saved ? [loop] : []),
    [`POST ${root}/loops`]: () => {
      saved = true;
      return json(loop, 201);
    },
  });
  const { user } = await renderScreens(scorecardsScreens, "/p/proj_1/improve?baseline=run_1");
  await user.type(await screen.findByRole("textbox", { name: "Improvement goal" }), loop.goal);
  await user.click(screen.getByRole("button", { name: "Start a loop" }));
  expect(await screen.findByRole("heading", { name: loop.goal })).toBeTruthy();
  expect(screen.getByRole("link", { name: "View baseline" }).getAttribute("href")).toBe(
    "/p/proj_1/scores/run_1?loop=loop_1",
  );
  expect(server.sent("POST", root + "/loops")[0]?.body).toEqual({ goal: loop.goal, baseline: loop.baseline });
});

it("reopens a goal by name and saves the decision against its revised page", async () => {
  const root = "/api/projects/proj_1";
  const loop = { id: "loop_1", goal: "Clarify pricing", baseline: "run_1" };
  const outcome = { revision: "run_2", decision: "Keep the new headline." };
  let closed = false;
  fakeApi({
    [`GET ${root}/score-runs`]: () => json([scoreRun({ id: "run_2", created_at: "2026-03-08T10:00:00Z" }), scoreRun()]),
    [`GET ${root}/loops`]: () => json([{ ...loop, outcome: closed ? outcome : null }]),
    [`POST ${root}/loops/loop_1/decision`]: ({ body }) => {
      expect(body).toEqual(outcome);
      closed = true;
      return json({ ...loop, outcome });
    },
  });
  const { user, address } = await renderScreens(scorecardsScreens, "/p/proj_1/improve");
  expect(await screen.findByText("Review revised score")).toBeTruthy();
  await user.click(await screen.findByRole("link", { name: loop.goal }));
  expect(address()).toBe("/p/proj_1/improve?loop=loop_1");
  expect(screen.getByRole("heading", { level: 1 }).textContent, "an opened loop is headed by its goal").toBe(loop.goal);
  expect(screen.getByRole("link", { name: "Review revised score" }).getAttribute("href")).toContain("/scores/run_2");
  await user.type(screen.getByRole("textbox", { name: "What did you decide?" }), outcome.decision);
  await user.click(screen.getByRole("button", { name: "Save decision" }));
  expect(await screen.findByText(outcome.decision)).toBeTruthy();
  // The way back to every loop is the header's trail, as on every item's page.
  await user.click(
    within(screen.getByRole("navigation", { name: "Breadcrumb" })).getByRole("link", { name: "Improve" }),
  );
  expect(await screen.findByRole("region", { name: "Completed loops" })).toBeTruthy();
});

it("offers scoring when a project has no usable baseline", async () => {
  fakeApi({ "GET /api/projects/proj_1/score-runs": () => json([]), "GET /api/projects/proj_1/loops": () => json([]) });
  await renderScreens(scorecardsScreens, "/p/proj_1/improve");
  expect((await screen.findByRole("link", { name: "Score a page" })).getAttribute("href")).toBe("/p/proj_1/scorecards");
});

it("marks each loop with its baseline's grade and its latest revision's, so progress shows without opening a run", async () => {
  const root = "/api/projects/proj_1";
  fakeApi({
    [`GET ${root}/score-runs`]: () =>
      json([
        scoreRun({ id: "run_2", created_at: "2026-03-08T10:00:00Z", cards: [runCard({ score: 84.2 })] }),
        scoreRun({ id: "run_1", cards: [runCard({ score: 62.4 })] }),
      ]),
    [`GET ${root}/loops`]: () => json([{ id: "loop_1", goal: "Clarify pricing", baseline: "run_1", outcome: null }]),
  });
  const { user } = await renderScreens(scorecardsScreens, "/p/proj_1/improve");
  const row = (await screen.findByRole("link", { name: "Clarify pricing" })).closest("li");
  expect(row?.textContent, "baseline then revision, each spoken as a grade").toMatch(/grade D−→to grade B/);

  // The pickers name each score's grade, so two captures of one page can be told apart by how they did.
  await user.click(screen.getByRole("link", { name: "Clarify pricing" }));
  // The goal heads the screen; the loop itself is the section named by where it stands.
  const view = await screen.findByRole("region", { name: "Active loop" });
  const baselineLine = within(view).getByRole("link", { name: "View baseline" }).parentElement;
  expect(baselineLine?.textContent, "the baseline's score and grade beside its link").toContain("62grade D−");
  expect(within(view).getByRole("button", { name: /Revised score/ }).textContent).toContain("84, B");
});

it("marks a loop with its baseline's grade alone until a revision is scored", async () => {
  const root = "/api/projects/proj_1";
  fakeApi({
    [`GET ${root}/score-runs`]: () => json([scoreRun({ id: "run_1", cards: [runCard({ score: 91 })] })]),
    [`GET ${root}/loops`]: () => json([{ id: "loop_1", goal: "Clarify pricing", baseline: "run_1", outcome: null }]),
  });
  await renderScreens(scorecardsScreens, "/p/proj_1/improve");
  const row = (await screen.findByRole("link", { name: "Clarify pricing" })).closest("li");
  expect(row?.textContent).toContain("grade A");
  expect(row?.textContent, "no arrow to a revision that does not exist").not.toContain("to grade");
});

describe("the revision review sheet", () => {
  const root = "/api/projects/proj_1";
  const goal = "Make the proof land";
  const baseline = scoreRunDetail({
    id: "run_1",
    cards: [runCard({ score: 62, low: 58, high: 66 })],
    evaluations: [evaluation({ total: 62, low: 58, high: 66 })],
  });
  const revision = scoreRunDetail({
    id: "run_2",
    created_at: "2026-03-08T10:00:00Z",
    cards: [runCard({ score: 80, low: 76, high: 84 })],
    evaluations: [evaluation({ total: 80, low: 76, high: 84 })],
  });

  /** Serve a loop on run_1 and its revision run_2, each run's detail as given. */
  function serve(outcome: { revision: string; decision: string } | null = null, after = revision) {
    fakeApi({
      [`GET ${root}/score-runs`]: () => json([after, baseline]),
      [`GET ${root}/loops`]: () => json([{ id: "loop_1", goal, baseline: "run_1", outcome }]),
      [`GET ${root}/score-runs/run_1`]: () => json(baseline),
      [`GET ${root}/score-runs/run_2`]: () => json(after),
    });
  }

  it("compares the card score and questions and distinguishes overlapping ranges", async () => {
    serve();
    await renderScreens(scorecardsScreens, "/p/proj_1/improve?loop=loop_1");
    const sheet = await screen.findByRole("article", { name: "Revision review" });
    expect(within(sheet).getByText("+18, beyond noise")).toBeTruthy();
    expect(within(sheet).getByRole("region", { name: "Criterion by criterion" }).textContent).toContain(
      "No change, within noise",
    );
  });

  it("shows no changes when the scorecard was edited between the runs", async () => {
    const edited = revision.evaluations.map((e) => Object.assign(structuredClone(e), { card_id: "card_2" }));
    serve(null, { ...revision, evaluations: edited });
    await renderScreens(scorecardsScreens, "/p/proj_1/improve?loop=loop_1");
    const sheet = await screen.findByRole("article", { name: "Revision review" });
    expect(sheet.textContent, "says why").toContain("Compare runs using the same scorecard version");
    expect(sheet.textContent, "claims no change").not.toContain("beyond noise");
  });

  it("prints the review from its own button", async () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => {});
    serve();
    const { user } = await renderScreens(scorecardsScreens, "/p/proj_1/improve?loop=loop_1");
    await screen.findByRole("article", { name: "Revision review" });
    await user.click(screen.getByRole("button", { name: "Print review" }));
    expect(print, "the browser's print dialog, which also saves a PDF").toHaveBeenCalledOnce();
  });

  it("writes the team's decision at the foot of a completed loop's sheet", async () => {
    serve({ revision: "run_2", decision: "Ship the new proof section." });
    await renderScreens(scorecardsScreens, "/p/proj_1/improve?loop=loop_1");
    const sheet = await screen.findByRole("article", { name: "Revision review" });
    expect(within(sheet).getByText("Ship the new proof section.")).toBeTruthy();
  });
});

describe("scoring a loop's revision", () => {
  const root = "/api/projects/proj_1";
  const loop = { id: "loop_1", goal: "Clarify pricing", baseline: "run_1", outcome: null };
  const open = async (baseline: ReturnType<typeof scoreRun>) => {
    fakeApi({ [`GET ${root}/score-runs`]: () => json([baseline]), [`GET ${root}/loops`]: () => json([loop]) });
    await renderScreens(scorecardsScreens, "/p/proj_1/improve?loop=loop_1");
    return (await screen.findByRole("link", { name: "Score revised page" })).getAttribute("href");
  };

  it("scores the revised page with the baseline's scorecard, so the two compare", async () => {
    expect(await open(scoreRun({ id: "run_1", url: "https://acme.example/pricing", scorecard_ids: ["card_4"] }))).toBe(
      "/p/proj_1/scorecards/card_4?tab=score&url=https%3A%2F%2Facme.example%2Fpricing&loop=loop_1",
    );
  });
});

it("offers content optimization as Improve's second section", async () => {
  fakeApi({ "GET /api/projects/proj_1/score-runs": () => json([]), "GET /api/projects/proj_1/loops": () => json([]) });
  await renderScreens(scorecardsScreens, "/p/proj_1/improve");
  const sections = within(await screen.findByRole("navigation", { name: "Improve sections" }));
  expect(sections.getByRole("link", { name: "Loops" }).getAttribute("aria-current")).toBe("page");
  expect(sections.getByRole("link", { name: "Optimize content" }).getAttribute("href")).toBe(
    "/p/proj_1/improve/optimize",
  );
});
