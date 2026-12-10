/** Where the overview sends a founder to score: addresses built from the scorecards module's own. */
import type { CardListing, ScoreRunOut } from "@/general/frontend/backend_api/types";
import { scorecardTabHref, scoringHref } from "@/scorecards/frontend/links";

/** Scoring a page with one scorecard: the card's own Score tab. */
export function scoreWithHref(project: string, scorecard: CardListing): string {
  return scorecardTabHref(project, scorecard.url_segment ?? scorecard.scorecard_revision_id, "score");
}

/** The first score: straight to the project's only scorecard, or to Scoring to choose among several. */
export function firstScoreHref(project: string, scorecards: CardListing[]): string {
  return scorecards.length === 1 ? scoreWithHref(project, scorecards[0]) : scoringHref(project);
}

/**
 * Scoring a page again as it was last scored: with the run's scorecard and the page's address filled in. A run
 * of several cards goes to Scoring with the address, and a document to the card's upload, since a file cannot be
 * carried in an address.
 */
export function scoreAgainHref(project: string, run: ScoreRunOut): string {
  const { scoring_input: input } = run;
  if (run.evaluation_summaries.length === 1) {
    const summary = run.evaluation_summaries[0];
    return scorecardTabHref(project, summary.url_segment ?? summary.scorecard_revision_id, "score", {
      url: input.kind === "web" ? input.url : null,
      document: input.kind === "document",
    });
  }
  return input.kind === "document"
    ? scoringHref(project)
    : `${scoringHref(project)}?${new URLSearchParams({ url: input.url }).toString()}`;
}
