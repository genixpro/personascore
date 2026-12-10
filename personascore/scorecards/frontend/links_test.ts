// @module-tag unit
/** The scorecards module's addresses: each matches its route in screens.ts and keeps an odd id inside one path segment. */
import { describe, expect, it } from "vitest";
import {
  improveHref,
  scorecardHref,
  scorecardsHref,
  scorecardTabHref,
  scorecardWizardHref,
  scoreRunHref,
  scoresHref,
  scoringHref,
} from "./links";
import { scorecardsScreens } from "./screens";

describe("scorecards links", () => {
  it("builds the addresses of a project's scores and of one run, which are the routes the screens are registered at", () => {
    expect(scoresHref("proj_1"), "the scores route is /p/:project/scores").toBe("/p/proj_1/scores");
    expect(scoreRunHref("proj_1", "run_1"), "a run sits under its project's scores").toBe("/p/proj_1/scores/run_1");
    expect(
      scorecardsScreens.map((s) =>
        s.path
          .replace(":project", "proj_1")
          .replace(":card", "card_1")
          .replace(":run", "run_1")
          .replace(":step?", "start"),
      ),
      "the registered routes, with the ids filled in, are those addresses",
    ).toEqual([
      scorecardsHref("proj_1"),
      scorecardWizardHref("proj_1"),
      scorecardHref("proj_1", "card_1"),
      improveHref("proj_1"),
      scoresHref("proj_1"),
      scoreRunHref("proj_1", "run_1"),
    ]);
  });

  it("opens Scoring on the scorecards, and a card at a named tab with the context it was given", () => {
    expect(scoringHref("proj_1"), "Scoring is the scorecard list").toBe(scorecardsHref("proj_1"));
    expect(scorecardTabHref("proj_1", "card_1", "score"), "the tab rides in the query").toBe(
      "/p/proj_1/scorecards/card_1?tab=score",
    );
    expect(
      scorecardTabHref("proj_1", "card_1", "score", { url: "https://a.example/?x=1&y", loop: "loop_1" }),
      "an address and a loop ride beside it, escaped",
    ).toBe("/p/proj_1/scorecards/card_1?tab=score&url=https%3A%2F%2Fa.example%2F%3Fx%3D1%26y&loop=loop_1");
    expect(
      scorecardTabHref("proj_1", "card_1", "history", { url: null, loop: undefined }),
      "missing context is left out",
    ).toBe("/p/proj_1/scorecards/card_1?tab=history");
  });

  it("encodes the ids, so one containing a slash cannot point at another route", () => {
    expect(scoresHref("a/b"), "the project's slash is escaped").toBe("/p/a%2Fb/scores");
    expect(scoreRunHref("proj_1", "a?b"), "the run's question mark is escaped").toBe("/p/proj_1/scores/a%3Fb");
    expect(scorecardWizardHref("proj_1", "authoring-source", "per/1"), "the persona rides in the query, escaped").toBe(
      "/p/proj_1/scorecards/new/authoring-source?persona=per%2F1",
    );
  });
});
