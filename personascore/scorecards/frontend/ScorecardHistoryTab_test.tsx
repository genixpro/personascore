// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * A scorecard's History tab through its route (`/p/:project/scorecards/:card?tab=history`): every run graded with
 * the card, finished or not, newest first, those graded with an earlier revision marked; an empty history offering
 * to score a page; and a failed read recovering on retry. The API is a fake (api_testing.ts).
 */
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { failure, fakeApi, json, type ApiCall } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { cardDetail, job, runCard, scoreRun } from "./scorecards_testing";
import { scorecardsScreens } from "./screens";

const HISTORY = "GET /api/projects/proj_1/score-runs?scorecard_id=scl_1";
const path = "/p/proj_1/scorecards/card_2?tab=history";

/** A server holding `card_2`, the second and current revision of its card, plus the routes a test is about. */
function fakeServer(routes: Record<string, (call: ApiCall) => Response> = {}) {
  return fakeApi({
    "GET /api/projects/proj_1/scorecards/card_2": () =>
      json(cardDetail({ scorecard_revision_id: "card_2", current_revision_id: "card_2", revision_number: 2 })),
    [HISTORY]: () => json([]),
    ...routes,
  });
}

describe("ScorecardHistoryTab", () => {
  it("lists every run of the card, finished or not, marking those graded with an earlier revision", async () => {
    fakeServer({
      [HISTORY]: () =>
        json([
          scoreRun({
            id: "run_3",
            scorecard_revision_ids: ["card_2"],
            job: job({ state: "running" }),
            evaluation_summaries: [runCard({ scorecard_revision_id: "card_2", score: null })],
          }),
          scoreRun({
            id: "run_1",
            scoring_input: { kind: "web", url: "https://acme.example/pricing", viewport: "desktop" },
            scorecard_revision_ids: ["card_1"],
            evaluation_summaries: [
              runCard({ score: 62.4, low: 57.6, high: 66.2 }),
              runCard({ scorecard_revision_id: "card_extra", scorecard_id: "scl_extra", score: 91 }),
            ],
          }),
        ]),
    });
    const { user, address } = await renderScreens(scorecardsScreens, path);
    const table = await screen.findByRole("grid", { name: "Scoring runs" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows, "finished runs are history too").toHaveLength(2);
    expect(within(rows[0]).queryByText("Earlier revision of this scorecard"), "graded with this revision").toBeNull();
    expect(within(rows[1]).getByText("Earlier revision of this scorecard")).toBeTruthy();
    expect(rows[1].textContent).toContain("Score 62 (58–66)");
    await user.click(within(rows[1]).getByText(/7 Mar 2026/));
    expect(address(), "a row opens its run").toBe("/p/proj_1/scores/run_1");
  });

  it("offers to score a page when the card has no history", async () => {
    fakeServer();
    await renderScreens(scorecardsScreens, path);
    expect(await screen.findByText("No pages scored with this scorecard yet")).toBeTruthy();
    const score = screen.getAllByRole("link", { name: "Score a page" });
    expect(score.map((l) => l.getAttribute("href"))).toContain("/p/proj_1/scorecards/card_2?tab=score");
  });

  it("shows why the history could not be loaded, and loads it on retry", async () => {
    let attempts = 0;
    fakeServer({ [HISTORY]: () => (++attempts === 1 ? failure(500, "The database is unavailable.") : json([])) });
    const { user } = await renderScreens(scorecardsScreens, path);
    expect((await screen.findByRole("alert")).textContent).toContain("The database is unavailable.");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(await screen.findByText("No pages scored with this scorecard yet")).toBeTruthy();
  });
});
