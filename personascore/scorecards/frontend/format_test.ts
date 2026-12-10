// @module-tag unit
/** How scores, ranges, criteria, addresses, costs and job states are worded on the scorecards screens. */
import { describe, expect, it } from "vitest";
import type { JobState } from "@/general/frontend/backend_api/types";
import {
  BLOCKING_LINE,
  criterionLabel,
  formatCost,
  jobStateMark,
  letterGrade,
  pageName,
  scoreRange,
  signedChange,
  scoreWithRange,
  wholeScore,
} from "./format";

describe("scores", () => {
  it("shows a score as a whole number, rounded to the nearest", () => {
    expect(wholeScore(62.4), "rounded down").toBe("62");
    expect(wholeScore(62.5), "a half rounds up").toBe("63");
    expect(wholeScore(0), "zero is a score, not a blank").toBe("0");
  });

  it("joins the lowest and highest grade with an en dash", () => {
    expect(scoreRange(57.6, 66.2), "both ends are whole numbers").toBe("58–66");
  });

  it("shows a score with its range, and nothing when there is no score", () => {
    expect(scoreWithRange(62.4, 57.6, 66.2), "the score, then its range in brackets").toBe("62 (58–66)");
    expect(scoreWithRange(null, null, null), "no score: nothing to show").toBeNull();
    expect(scoreWithRange(62.4, null, 66.2), "a score missing an end of its range is shown alone").toBe("62");
  });
});

describe("letterGrade", () => {
  it("uses 50 as the first passing score only on calibrated runs", () => {
    expect(letterGrade(49.99, 50)).toBe("F");
    expect(letterGrade(50, 50)).toBe("D");
    expect(letterGrade(50, 60)).toBe("F");
    expect(letterGrade(89.99, 50)).toBe("A");
    expect(letterGrade(90, 50)).toBe("A+");
  });

  it("grades on the US scale, each band split into thirds", () => {
    expect(letterGrade(100), "the top of the scale").toBe("A");
    expect(letterGrade(90), "A starts at 90, with no A+").toBe("A");
    expect(letterGrade(89.9), "just under 90 is the top third of B").toBe("B+");
    expect(letterGrade(83.4), "the middle third of B").toBe("B");
    expect(letterGrade(80), "the bottom of B").toBe("B−");
    expect(letterGrade(74), "the middle of C").toBe("C");
    expect(letterGrade(70), "the bottom of C").toBe("C−");
    expect(letterGrade(66.7), "the top third of D").toBe("D+");
    expect(letterGrade(63.3), "the bottom third of D").toBe("D−");
    expect(letterGrade(60), "D starts at the blocking line").toBe("D−");
    expect(letterGrade(59.5), "under 60 fails, though it rounds to 60 on screen").toBe("F");
    expect(letterGrade(0), "the bottom of the scale").toBe("F");
  });

  it("fails a score exactly when it is below the blocking line", () => {
    for (let score = 0; score <= 100; score += 0.5) {
      expect(letterGrade(score) === "F", `score ${score}`).toBe(score < BLOCKING_LINE);
    }
  });
});

describe("criterionLabel", () => {
  it("turns a criterion's id into a short column heading", () => {
    expect(criterionLabel("relevance"), "one word is capitalised").toBe("Relevance");
    expect(criterionLabel("next_step"), "an underscore becomes a space").toBe("Next step");
  });
});

describe("pageName", () => {
  it("drops the scheme and a front page's lone slash, and keeps the path and query of any other page", () => {
    expect(pageName("https://acme.example/"), "a site's front page is its host").toBe("acme.example");
    expect(pageName("https://acme.example/pricing?plan=team"), "another page keeps what tells it apart").toBe(
      "acme.example/pricing?plan=team",
    );
  });

  it("shows an address it cannot parse as it is", () => {
    expect(pageName("not an address"), "nothing is lost").toBe("not an address");
  });
});

describe("formatCost", () => {
  it("shows dollars and cents, words for less than a cent, and nothing for no cost", () => {
    expect(formatCost(0.034), "to the cent").toBe("$0.03");
    expect(formatCost(1.5), "two decimals always").toBe("$1.50");
    expect(formatCost(0.004), "under a cent would round to zero").toBe("under $0.01");
    expect(formatCost(0), "nothing spent: nothing said").toBeNull();
  });
});

describe("job states", () => {
  it("gives each state its word and tone", () => {
    expect(
      (["queued", "running", "done", "failed"] as const).map((s) => jobStateMark(s)),
      "the four states a job can be in",
    ).toEqual([
      { label: "Queued", tone: "neutral" },
      { label: "Running", tone: "open" },
      { label: "Done", tone: "holds" },
      { label: "Failed", tone: "not-hold" },
    ]);
  });

  it("shows a state this build does not know in plain words, without a verdict", () => {
    expect(jobStateMark("timed_out" as JobState), "a newer server's state").toEqual({
      label: "Timed out",
      tone: "neutral",
    });
  });
});

describe("signedChange", () => {
  it("signs a rise with a plus and a fall with a true minus, and says when nothing moved", () => {
    expect([signedChange(13), signedChange(-9), signedChange(0)]).toEqual(["+13", "−9", "No change"]);
  });
});
