/** Where the overview sends a founder to score: addresses built from the scorecards module's own. */
import type { CardListing, ScorecardRunOut } from "@/general/frontend/backend_api/types";
import { scorecardTabHref, scoringHref } from "@/scorecards/frontend/links";

/** Scoring a page with one scorecard: the card's own Score tab. */
export function scoreWithHref(project: string, card: CardListing): string {
  return scorecardTabHref(project, card.url_segment ?? card.id, "score");
}

/** The first score: straight to the project's only scorecard, or to Scoring to choose among several. */
export function firstScoreHref(project: string, cards: CardListing[]): string {
  return cards.length === 1 ? scoreWithHref(project, cards[0]) : scoringHref(project);
}

/**
 * Scoring a page again as it was last scored: with the run's scorecard and the page's address filled in. A run
 * of several cards goes to Scoring with the address, and a document to the card's upload, since a file cannot be
 * carried in an address.
 */
export function scoreAgainHref(project: string, run: ScorecardRunOut): string {
  const document = run.source?.kind === "document";
  if (run.cards.length === 1) {
    const card = run.cards[0];
    return scorecardTabHref(project, card.url_segment ?? card.card_id, "score", {
      url: document ? null : run.url,
      document,
    });
  }
  return document
    ? scoringHref(project)
    : `${scoringHref(project)}?${new URLSearchParams({ url: run.url }).toString()}`;
}
