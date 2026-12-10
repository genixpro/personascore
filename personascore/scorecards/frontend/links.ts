/**
 * The addresses of the scorecards module's screens, built in one place so a link, a redirect, the sidebar and a
 * test all agree with the routes in screens.ts.
 */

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

/** A project's scorecards: the Scoring section's landing page, listing every card a page can be judged by. */
export function scorecardsHref(project: string) {
  return `/p/${encodeURIComponent(project)}/scorecards`;
}

/** A stable link to an immutable scorecard version. */
export function scorecardHref(project: string, card: string) {
  return `${scorecardsHref(project)}/${encodeURIComponent(card).replace("%40", "@")}`;
}

/** Where the sidebar's Scoring goes: the project's scorecards, from which a card is opened to score a page. */
export function scoringHref(project: string): string {
  return scorecardsHref(project);
}

/** The sections of a scorecard's page, kept in its address as `?tab=`. */
export type ScorecardTab = "questions" | "score" | "history";

/**
 * A scorecard's page at one of its tabs, with optional context beside it: the page to score (`url`) and the
 * improvement loop the score belongs to (`loop`). Empty context is left out of the address.
 */
export function scorecardTabHref(
  project: string,
  card: string,
  tab: ScorecardTab,
  context: { url?: string | null; loop?: string | null; document?: boolean } = {},
): string {
  const query = new URLSearchParams({ tab });
  if (context.document) query.set("source", "document");
  if (context.url) query.set("url", context.url);
  if (context.loop) query.set("loop", context.loop);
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

/** The project workspace for intentional improvement goals. */
export function improveHref(project: string): string {
  return `/p/${encodeURIComponent(project)}/improve`;
}

/**
 * Improve's second section: content optimization. The address lives here, under Improve, so the loops page can
 * link to it; the screens themselves belong to the optimizer module (optimizer/frontend/screens.ts).
 */
export function optimizeHref(project: string): string {
  return `${improveHref(project)}/optimize`;
}

/** Improve's sections, each a page: loops that follow a page over time, and content written and judged here. */
export function improveSections(project: string) {
  return [
    { href: improveHref(project), label: "Loops", end: true },
    { href: optimizeHref(project), label: "Optimize content" },
  ];
}

/** Open a single named goal while retaining Improve as the active sidebar destination. */
export function loopHref(project: string, loop: string): string {
  return improveHref(project) + "?loop=" + encodeURIComponent(loop);
}
