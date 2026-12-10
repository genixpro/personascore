/**
 * A score as shown: a whole number. Scores are means of several grades, and their decimals are far inside the
 * range shown beside them, so printing them would suggest a precision the grading does not have.
 */
export function wholeScore(score: number): string {
  return String(Math.round(score));
}

/** The lowest and highest grade as "58–66" (an en dash, as ranges are set). */
export function scoreRange(low: number, high: number): string {
  return `${wholeScore(low)}–${wholeScore(high)}`;
}

/** A score with its range, "62 (58–66)"; null when there is no score (grading failed, or the run is not done). */
export function scoreWithRange(score: number | null, low: number | null, high: number | null): string | null {
  if (score === null) return null;
  // A score always comes with its range; should one end be missing, the score alone is still worth showing.
  return low === null || high === null ? wholeScore(score) : `${wholeScore(score)} (${scoreRange(low, high)})`;
}
