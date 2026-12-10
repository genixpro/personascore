// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * You revise, end to end: the wizard starts one from a finished score, its page lists every later score of the page
 * as a new version, lays one beside the starting version on the review sheet, and records the team's decision.
 */
import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import type { ImprovementDetailOut } from "@/general/frontend/backend_api/types";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { evaluation, runCard, scoreRun, scoreRunDetail } from "@/scorecards/frontend/scorecards_testing";
import { revised, revisedDetail, scoredPage } from "./improvements_testing";
import { improvementsScreens } from "./screens";

const ROOT = "/api/projects/proj_1";
const PAGE = "/p/proj_1/improve/imp_2";

afterEach(() => sessionStorage.clear());

const starting = scoreRunDetail({
  id: "run_1",
  scoring_input: { kind: "web", url: "https://acme.example/pricing", viewport: "desktop" },
  evaluation_summaries: [runCard({ score: 62, low: 58, high: 66 })],
  evaluations: [evaluation({ score: 62, low: 58, high: 66 })],
});
const later = scoreRunDetail({
  id: "run_2",
  scoring_input: { kind: "web", url: "https://acme.example/pricing", viewport: "desktop" },
  created_at: "2026-03-08T10:00:00Z",
  evaluation_summaries: [runCard({ score: 80, low: 76, high: 84 })],
  evaluations: [evaluation({ score: 80, low: 76, high: 84 })],
});

/** Serve one You revise improvement and both of its runs' details. */
function serve(detail: ImprovementDetailOut, after = later, first = starting) {
  return fakeApi({
    [`GET ${ROOT}/improvements/imp_2`]: () => json(detail),
    [`GET ${ROOT}/improvements`]: () => json([detail]),
    [`GET ${ROOT}/score-runs/run_1`]: () => json(first),
    [`GET ${ROOT}/score-runs/run_2`]: () => json(after),
  });
}

describe("starting one", () => {
  it("starts from the score the founder came from: name it, then confirm the starting version", async () => {
    const made = revised();
    const server = fakeApi({
      [`GET ${ROOT}/score-runs`]: () => json([scoreRun({ id: "run_1" })]),
      [`POST ${ROOT}/improvements`]: () => json(made, 201),
      [`GET ${ROOT}/improvements/imp_2`]: () =>
        json(revisedDetail({ versions: [scoredPage()], best_version_id: null })),
      [`GET ${ROOT}/score-runs/run_1`]: () => json(starting),
    });
    const { user, address } = await renderScreens(improvementsScreens, "/p/proj_1/improve/new/goal?starting=run_1");
    await user.type(await screen.findByRole("textbox", { name: "Name this improvement" }), made.name);
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(address()).toBe("/p/proj_1/improve/new/starting");
    expect(screen.getByRole("button", { name: /Starting version/ }).textContent, "the score sent here").toContain(
      "acme.example",
    );
    await user.click(screen.getByRole("button", { name: "Start the improvement" }));
    expect(await screen.findByRole("heading", { level: 1, name: made.name })).toBeTruthy();
    expect(address()).toBe(PAGE);
    expect(server.sent("POST", `${ROOT}/improvements`)[0]?.body).toEqual({
      name: made.name,
      goal: "",
      starting_version_id: "run_1",
    });
  });

  it("asks who will make the new versions first, and offers scoring when there is no finished score", async () => {
    fakeApi({ [`GET ${ROOT}/score-runs`]: () => json([]) });
    const { user, address } = await renderScreens(improvementsScreens, "/p/proj_1/improve/new/starting");
    expect(address(), "a later step waits for the first").toBe("/p/proj_1/improve/new/who");
    await user.click(await screen.findByRole("radio", { name: /You revise/ }));
    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.type(await screen.findByRole("textbox", { name: "Name this improvement" }), "Clarify pricing");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect((await screen.findByRole("link", { name: "Score a page" })).getAttribute("href")).toBe(
      "/p/proj_1/scorecards",
    );
  });
});

describe("its page", () => {
  it("lists the starting version and each new one, and saves the decision against the version kept", async () => {
    const decision = { version_id: "run_2", note: "Keep the new headline." };
    let decided = false;
    const server = fakeApi({
      [`GET ${ROOT}/improvements/imp_2`]: () => json(revisedDetail(decided ? { decision } : {})),
      [`GET ${ROOT}/improvements`]: () => json([]),
      [`GET ${ROOT}/score-runs/run_1`]: () => json(starting),
      [`GET ${ROOT}/score-runs/run_2`]: () => json(later),
      [`POST ${ROOT}/improvements/imp_2/decision`]: () => {
        decided = true;
        return json(revised({ decision }));
      },
    });
    const { user } = await renderScreens(improvementsScreens, PAGE);
    expect(await screen.findByText(/^You revise/)).toBeTruthy();
    const versions = within(await screen.findByRole("list", { name: "Versions" }));
    expect(versions.getAllByRole("link").map((l) => l.textContent)).toEqual(["Starting version", "New version"]);
    expect(versions.getByRole("link", { name: "New version" }).getAttribute("href")).toBe(
      "/p/proj_1/scores/run_2?improvement=imp_2",
    );
    await screen.findByRole("article", { name: "Version review" });
    await user.type(screen.getByRole("textbox", { name: "What did you decide, and why?" }), decision.note);
    await user.click(screen.getByRole("button", { name: "Save decision" }));
    expect((await screen.findAllByText(decision.note)).length).toBeGreaterThan(0);
    expect(server.sent("POST", `${ROOT}/improvements/imp_2/decision`)[0]?.body).toEqual(decision);
    expect(screen.queryByRole("button", { name: "Save decision" }), "decided once").toBeNull();
  });

  it("scores a new version with the starting version's scorecard, so the two compare", async () => {
    const onCard4 = { ...starting, evaluation_summaries: [runCard({ scorecard_revision_id: "card_4" })] };
    serve(revisedDetail({ versions: [scoredPage()], best_version_id: null, version_count: 0 }), later, onCard4);
    await renderScreens(improvementsScreens, PAGE);
    expect((await screen.findByRole("link", { name: "Score a new version" })).getAttribute("href")).toBe(
      "/p/proj_1/scorecards/card_4?tab=score&url=https%3A%2F%2Facme.example%2Fpricing&improvement=imp_2",
    );
    expect(screen.getByText(/No new version yet/)).toBeTruthy();
  });

  it("opens an old improvement loop address as the improvement it became", async () => {
    serve(revisedDetail());
    const { address } = await renderScreens(improvementsScreens, "/p/proj_1/improve?loop=imp_2");
    expect(await screen.findByRole("heading", { level: 1, name: "Clarify pricing" })).toBeTruthy();
    expect(address()).toBe(PAGE);
  });
});

describe("the review sheet", () => {
  it("compares the card score and questions and distinguishes overlapping ranges", async () => {
    serve(revisedDetail());
    await renderScreens(improvementsScreens, PAGE);
    const sheet = await screen.findByRole("article", { name: "Version review" });
    expect(within(sheet).getByText("+18, beyond noise")).toBeTruthy();
    expect(within(sheet).getByRole("region", { name: "Criterion by criterion" }).textContent).toContain(
      "No change, within noise",
    );
  });

  it("shows no changes when the scorecard was edited between the runs", async () => {
    const edited = later.evaluations.map((e) => Object.assign(structuredClone(e), { scorecard_revision_id: "card_2" }));
    serve(revisedDetail(), { ...later, evaluations: edited });
    await renderScreens(improvementsScreens, PAGE);
    const sheet = await screen.findByRole("article", { name: "Version review" });
    expect(sheet.textContent, "says why").toContain("Compare runs using the same scorecard revision");
    expect(sheet.textContent, "claims no change").not.toContain("beyond noise");
  });

  it("prints the review from its own button", async () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => {});
    serve(revisedDetail());
    const { user } = await renderScreens(improvementsScreens, PAGE);
    await screen.findByRole("article", { name: "Version review" });
    await user.click(screen.getByRole("button", { name: "Print review" }));
    expect(print, "the browser's print dialog, which also saves a PDF").toHaveBeenCalledOnce();
  });

  it("writes the team's decision at the foot of a decided improvement's sheet", async () => {
    serve(revisedDetail({ decision: { version_id: "run_2", note: "Ship the new proof section." } }));
    await renderScreens(improvementsScreens, PAGE);
    const sheet = await screen.findByRole("article", { name: "Version review" });
    expect(within(sheet).getByText("Ship the new proof section.")).toBeTruthy();
  });
});
