/** Compare repeated card scores only when both runs used the same grading rubric and model. */
import type {
  CriterionResultOut,
  ScorecardRunDetailOut,
  ScoredEvaluationOut,
} from "@/general/frontend/backend_api/types";

/** A score with the range of its gradings, as a panel, a persona's total or a question reports it. */
export interface Scored {
  score: number;
  low: number | null;
  high: number | null;
}

/** How a score moved: by how much, as the printed figures differ, and whether that is beyond the noise. */
export interface Change {
  delta: number;
  real: boolean;
}

/** One question both runs graded, for one persona. */
export interface QuestionChange {
  id: string;
  question: string;
  before: CriterionResultOut;
  after: CriterionResultOut;
  change: Change;
}

/** Whether a score's range is known on both ends. */
function ranged(s: Scored): s is { score: number; low: number; high: number } {
  return s.low !== null && s.high !== null;
}

/**
 * How a score moved. The delta is the difference of the rounded figures, so it always matches the two numbers
 * printed beside it (72 → 84 reads +12, even from 71.5 and 84.4). Whether it is real comes from the ranges.
 */
export function changeBetween(before: Scored, after: Scored): Change {
  const delta = Math.round(after.score) - Math.round(before.score);
  const real = ranged(before) && ranged(after) && (after.low > before.high || after.high < before.low);
  return { delta, real };
}

/** A persona's verdict as a scored total, or null when their grading failed. */
function totalOf(evaluation: ScoredEvaluationOut | null): Scored | null {
  if (evaluation === null || evaluation.error !== null || evaluation.total === null) return null;
  return { score: evaluation.total, low: evaluation.low, high: evaluation.high };
}

/** The questions both verdicts graded, paired by id, in the revision's order. */
function questionsOf(before: ScoredEvaluationOut, after: ScoredEvaluationOut): QuestionChange[] {
  return after.criteria.flatMap((result) => {
    const earlier = before.criteria.find((c) => c.criterion_id === result.criterion_id);
    if (!earlier) return [];
    return [
      {
        id: result.criterion_id,
        question: result.question,
        before: earlier,
        after: result,
        change: changeBetween(earlier, result),
      },
    ];
  });
}

/** A scorecard's total change and the changes for the questions it asked. */
export function compareRuns(baseline: ScorecardRunDetailOut, revision: ScorecardRunDetailOut) {
  const before = baseline.evaluations[0] ?? null;
  const after = revision.evaluations[0] ?? null;
  const was = totalOf(before);
  const now = totalOf(after);
  if (
    baseline.cards.length !== 1 ||
    revision.cards.length !== 1 ||
    baseline.url !== revision.url ||
    baseline.viewport !== revision.viewport ||
    baseline.tier !== revision.tier ||
    (baseline.passing_score ?? 60) !== (revision.passing_score ?? 60) ||
    (baseline.judge && revision.judge
      ? JSON.stringify(baseline.judge) !== JSON.stringify(revision.judge)
      : before?.model !== after?.model) ||
    !before ||
    !after ||
    before.card_id !== after.card_id ||
    !was ||
    !now
  )
    return null;
  return { total: changeBetween(was, now), questions: questionsOf(before, after) };
}
