// @module-tag unit
/**
 * Comparing a baseline run with its revision: which changes are real and which are inside the grading noise, which
 * personas and questions can be compared at all, and which persona's verdict opens first.
 */
import { describe, expect, it } from "vitest";
import { changeBetween, compareRuns } from "./compare";
import { criterion, evaluation, runCard, scoreRunDetail } from "./scorecards_testing";

describe("changeBetween", () => {
  it("counts the change between the figures as printed, so the sheet's arithmetic adds up", () => {
    expect(
      changeBetween({ score: 71.5, low: 66, high: 75 }, { score: 84.4, low: 80, high: 88 }).delta,
      "72 to 84",
    ).toBe(12);
  });

  it("calls a change real only when the two ranges do not overlap", () => {
    expect(changeBetween({ score: 71, low: 66, high: 75 }, { score: 84, low: 80, high: 88 }).real).toBe(true);
    expect(changeBetween({ score: 84, low: 80, high: 88 }, { score: 71, low: 66, high: 75 }).real, "a fall too").toBe(
      true,
    );
    expect(changeBetween({ score: 70, low: 64, high: 75 }, { score: 73, low: 68, high: 78 }).real).toBe(false);
  });

  it("keeps a change whose ranges only touch inside the noise", () => {
    expect(changeBetween({ score: 70, low: 65, high: 75 }, { score: 80, low: 75, high: 85 }).real).toBe(false);
  });

  it("claims no real change when either side has no range to judge it by", () => {
    expect(changeBetween({ score: 40, low: null, high: null }, { score: 90, low: 85, high: 95 }).real).toBe(false);
  });
});

describe("compareRuns", () => {
  it("compares the same card revision question by question", () => {
    const before = scoreRunDetail();
    const after = scoreRunDetail({
      evaluations: [
        evaluation({
          score: 80,
          low: 77,
          high: 83,
          criterion_results: [criterion({ score: 82, low: 80, high: 84 }), criterion({ criterion_id: "unpaired" })],
        }),
      ],
    });
    const result = compareRuns(before, after);
    expect(result?.total.real).toBe(true);
    expect(result?.questions.map((question) => question.id)).toEqual(["relevance"]);
  });

  it("requires the same page, card revision and grader", () => {
    const before = scoreRunDetail();
    expect(
      compareRuns(
        before,
        scoreRunDetail({ scoring_input: { kind: "web", url: "https://another.example", viewport: "desktop" } }),
      ),
    ).toBeNull();
    expect(
      compareRuns(before, scoreRunDetail({ evaluations: [evaluation({ scorecard_revision_id: "card_2" })] })),
    ).toBeNull();
    expect(compareRuns(before, scoreRunDetail({ evaluations: [evaluation({ model: "different" })] }))).toBeNull();
  });

  it("does not compare a panel or a failed evaluation", () => {
    const before = scoreRunDetail();
    expect(
      compareRuns(
        before,
        scoreRunDetail({ evaluation_summaries: [runCard(), runCard({ scorecard_revision_id: "card_2" })] }),
      ),
    ).toBeNull();
    expect(
      compareRuns(before, scoreRunDetail({ evaluations: [evaluation({ score: null, error: "No score" })] })),
    ).toBeNull();
  });
});
