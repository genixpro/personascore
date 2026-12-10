/**
 * The old address of Scoring, which now redirects to the scorecards (`scoringHref`), and the parent of every run's
 * own address. The id is encoded, as in every address.
 */
export function scoresHref(projectId: string): string {
  return `/p/${encodeURIComponent(projectId)}/scores`;
}

/** One scoring run: its progress while it works, then its result. */
export function scoreRunHref(projectId: string, runId: string): string {
  return `${scoresHref(projectId)}/${encodeURIComponent(runId)}`;
}
