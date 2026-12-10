/**
 * How the scorecards screens word a score, a run's state and its cost. Kept apart from the screens so the list
 * and the run's own page say the same thing the same way, and so the rules can be tested without rendering.
 */
import type { JobState } from "@/general/frontend/backend_api/types";
import type { StatusTone } from "@/general/frontend/ui/display/Chips";
import { humanize } from "@/general/frontend/ui/display/format";

/**
 * The line a persona's total must reach not to count as a blocker. It is the API's rule (`PanelOut.blockers`);
 * the screens only name it, they never work out who is below it.
 */
export const BLOCKING_LINE = 60;

/**
 * A change between two printed scores, signed as a reader expects: "+13", "−9" with a true minus sign (U+2212, not a
 * hyphen, which reads as a dash), and "No change" for none.
 */
export function signedChange(delta: number): string {
  if (delta === 0) return "No change";
  return delta > 0 ? `+${delta}` : `−${Math.abs(delta)}`;
}

/**
 * A score as shown: a whole number. Scores are means of several grades, and their decimals are far inside the
 * range shown beside them, so printing them would suggest a precision the grading does not have.
 */
export function wholeScore(score: number): string {
  return String(Math.round(score));
}

/**
 * A score's letter grade on the US school scale: A from 90, B from 80, C from 70, D from 60, F below. Each band
 * from D to B is split into thirds (D−, D, D+); A has no A+, and F has no thirds. F begins exactly at
 * BLOCKING_LINE, so a persona the API lists as a blocker always shows an F. The grade is taken from the score as
 * scored, not as rounded for display, for the same reason: 59.6 shows as "60" but is below the line, and fails.
 * The letter is a friendly headline only; the figure and its range stay beside it as the measure.
 */
export function letterGrade(score: number, passingScore = BLOCKING_LINE): string {
  if (passingScore === 50) {
    if (score >= 90) return "A+";
    if (score >= 80) return "A";
    if (score >= 70) return "B";
    if (score >= 60) return "C";
    if (score >= 50) return "D";
    return "F";
  }
  if (score >= 90) return "A";
  if (score < BLOCKING_LINE) return "F";
  const band = Math.floor(score / 10); // 6 to 8: D, C or B
  const letter = ({ 6: "D", 7: "C", 8: "B" } as const)[band as 6 | 7 | 8];
  const within = score - band * 10; // 0 to under 10
  if (within < 10 / 3) return `${letter}−`;
  return within < 20 / 3 ? letter : `${letter}+`;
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

/**
 * A criterion's short name for a column heading, from its id on the scorecard: "next_step" is "Next step". The
 * API sends the id and the full question but no short label, and the ids are short words chosen to be read.
 */
export function criterionLabel(criterionId: string): string {
  return humanize(criterionId);
}

/**
 * A page's address as a heading: without the scheme, and without the lone slash of a site's front page. An address
 * that cannot be parsed is shown as it is.
 */
export function pageName(url: string): string {
  try {
    const { host, pathname, search } = new URL(url);
    return `${host}${pathname === "/" ? "" : pathname}${search}`;
  } catch {
    return url; // not an absolute address: nothing to shorten
  }
}

/**
 * The estimated price of a run's model calls, "$0.03"; null when nothing has been spent, so the screen says
 * nothing rather than "$0.00". An amount under a cent is said in words, because it would round to that zero.
 */
export function formatCost(usd: number): string | null {
  if (!(usd > 0)) return null;
  return usd < 0.01 ? "under $0.01" : `$${usd.toFixed(2)}`;
}

/** The word and the kit's status tone for each state of a run's job. */
const JOB_STATES: Record<JobState, { label: string; tone: StatusTone }> = {
  queued: { label: "Queued", tone: "neutral" },
  running: { label: "Running", tone: "open" },
  done: { label: "Done", tone: "holds" },
  failed: { label: "Failed", tone: "not-hold" },
};

/** How to show a job's state; a state from a newer server that this build does not know is shown in plain words. */
export function jobStateMark(state: JobState): { label: string; tone: StatusTone } {
  // The lookup is typed as always present, but the value comes from the server, which may be newer than this build.
  const known = JOB_STATES[state] as { label: string; tone: StatusTone } | undefined;
  return known ?? { label: humanize(state), tone: "neutral" };
}
