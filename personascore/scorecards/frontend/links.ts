/**
 * The addresses of the scorecards module's screens, built in one place so a link, a redirect, the sidebar and a
 * test all agree with the routes in screens.ts.
 */

export { scoreRunHref, scoresHref } from "@/general/frontend/navigation/scoreRunHref";
/** A project's scorecards: the Scoring section's landing page, listing every card a page can be judged by. */
export function scorecardsHref(project: string) {
  return `/p/${encodeURIComponent(project)}/scorecards`;
}

/** A stable link to an immutable scorecard revision. */
export function scorecardHref(project: string, card: string) {
  return `${scorecardsHref(project)}/${encodeURIComponent(card).replace("%40", "@")}`;
}

/** Where the sidebar's Scoring goes: the project's scorecards, from which a card is opened to score a page. */
export function scoringHref(project: string): string {
  return scorecardsHref(project);
}

/** The sections of a scorecard's page, kept in its address as `?tab=`. */
export type ScorecardTab = "criteria" | "score" | "history";

/**
 * A scorecard's page at one of its tabs, with optional context beside it: the page to score (`url`) and the
 * improvement the score is a new version for (`improvement`). Empty context is left out of the address.
 */
export function scorecardTabHref(
  project: string,
  card: string,
  tab: ScorecardTab,
  context: { url?: string | null; improvement?: string | null; document?: boolean } = {},
): string {
  const query = new URLSearchParams({ tab });
  if (context.document) query.set("source", "document");
  if (context.url) query.set("url", context.url);
  if (context.improvement) query.set("improvement", context.improvement);
  return `${scorecardHref(project, card)}?${query.toString()}`;
}

/** Open a new calibration draft tied to this immutable revision. */
export function scorecardRegenerateHref(project: string, step: string, base: string) {
  return scorecardWizardHref(project, step) + "?" + new URLSearchParams({ regenerate: base }).toString();
}

/** One step of the scorecard wizard; with `persona`, that persona starts out chosen to judge. */
export function scorecardWizardHref(project: string, step = "start", persona?: string) {
  const query = persona ? `?persona=${encodeURIComponent(persona)}` : "";
  return `${scorecardsHref(project)}/new/${encodeURIComponent(step)}${query}`;
}

/**
 * Improve (`/p/:project/improve`): every improvement in the project, both kinds (docs/design/improve.md). The
 * addresses live here, beside Scoring's, because a score links to the improvement it belongs to; the screens
 * belong to the improvements module (improvements/frontend/screens.ts).
 */
export function improveHref(project: string): string {
  return `/p/${encodeURIComponent(project)}/improve`;
}

/**
 * One step of the wizard that starts an improvement. With `starting`, a finished score starts out chosen as the
 * starting version, and the team revises it themselves.
 */
export function improveWizardHref(project: string, step = "who", starting?: string): string {
  const query = starting ? `?${new URLSearchParams({ starting }).toString()}` : "";
  return `${improveHref(project)}/new/${encodeURIComponent(step)}${query}`;
}

/** One improvement: its versions, how the best compares with the starting version, and the team's decision. */
export function improvementHref(project: string, improvement: string): string {
  return `${improveHref(project)}/${encodeURIComponent(improvement)}`;
}
