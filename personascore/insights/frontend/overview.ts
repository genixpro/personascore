/**
 * What the project overview makes of a project's records (docs/design/project-overview.md): whether the project
 * has a score yet and the steps towards one, what needs the founder next in a fixed order, and the latest scores
 * grouped three ways. It only reads the lists the screen has already loaded, so it is plain data in, plain data
 * out, and the screen draws what it returns.
 */
import type {
  CardListing,
  LoopOut,
  OptimizationOut,
  PersonaOut,
  RunCardOut,
  ScorecardRunOut,
} from "@/general/frontend/backend_api/types";
import { isActive } from "@/general/frontend/ui/display/JobProgress";
import { pageName } from "@/scorecards/frontend/format";

/** The project's lists, as the API returns them. */
export interface Records {
  personas: PersonaOut[];
  cards: CardListing[];
  runs: ScorecardRunOut[];
  loops: LoopOut[];
  optimizations: OptimizationOut[];
}

/** One scorecard's finished score in one run. */
export interface CardScore {
  run: ScorecardRunOut;
  card: RunCardOut;
  score: number;
  low: number | null;
  high: number | null;
}

/** A scorecard with its latest score and the one before it on the same page, for the change between them. */
export interface ScoreTile {
  card: CardListing;
  latest: CardScore | null;
  previous: CardScore | null;
}

/** A persona with the scorecards built from them; `weakest` is the lowest of their latest scores. */
export interface PanelTile {
  persona: PersonaOut;
  scores: ScoreTile[];
  weakest: ScoreTile | null;
}

/** A page or document the panel has graded: its newest run of any state, and each card's latest score on it. */
export interface PageTile {
  key: string;
  name: string;
  document: boolean;
  run: ScorecardRunOut;
  scores: { latest: CardScore; previous: CardScore | null }[];
}

export type StepId = "persona" | "research" | "scorecard" | "score";

/** A step towards the first score, done by what the project holds. */
export interface Step {
  id: StepId;
  done: boolean;
}

/** One thing that needs the founder. The order of the kinds here is the order they are offered in. */
export type NextItem =
  | { kind: "scoring"; run: ScorecardRunOut }
  | { kind: "optimizing"; optimization: OptimizationOut }
  | { kind: "decide"; loop: LoopOut; baseline: ScorecardRunOut; revision: ScorecardRunOut }
  | { kind: "rescore"; loop: LoopOut; baseline: ScorecardRunOut | null }
  | { kind: "weakest"; tile: ScoreTile & { latest: CardScore } }
  | { kind: "failed"; run: ScorecardRunOut }
  | { kind: "research"; persona: PersonaOut }
  | { kind: "scorecard"; persona: PersonaOut };

export interface Overview {
  /** Whether any run has finished with a score. Until one has, the overview shows the steps instead. */
  scored: boolean;
  steps: Step[];
  nextStep: StepId;
  /** The newest run still working, for a project waiting on its first score. */
  active: ScorecardRunOut | null;
  next: NextItem[];
  scores: ScoreTile[];
  panel: PanelTile[];
  pages: PageTile[];
}

/** A latest score at or above this needs no work, so it is not offered as the weakest. */
const STRONG = 90;

/** What tells two graded things apart: a document by its upload, a web page by its address. */
function pageKey(run: ScorecardRunOut): string {
  return run.source?.kind === "document" ? `document:${run.source.document_id}` : `web:${run.url}`;
}

/** A graded page's name as a founder reads it: the file's name, or the address without its scheme. */
export function pageLabel(run: ScorecardRunOut): string {
  return run.source?.kind === "document" ? run.source.filename : pageName(run.url);
}

function newestFirst(runs: ScorecardRunOut[]): ScorecardRunOut[] {
  return [...runs].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
}

/** Every finished card score in the given runs, in the runs' order. */
function cardScores(runs: ScorecardRunOut[]): CardScore[] {
  return runs.flatMap((run) =>
    run.job.state === "done"
      ? run.cards.flatMap((card) =>
          card.score === null ? [] : [{ run, card, score: card.score, low: card.low, high: card.high }],
        )
      : [],
  );
}

/** A card's latest score among `scores` (newest first), and the one before it on the same page. */
function latestAndPrevious(scores: CardScore[], lineage: string) {
  const own = scores.filter((entry) => entry.card.lineage === lineage);
  const latest = own[0] ?? null;
  const previous = latest ? (own.slice(1).find((entry) => pageKey(entry.run) === pageKey(latest.run)) ?? null) : null;
  return { latest, previous };
}

/**
 * The later scores an open loop could take as its revision, newest first: the same page, scorecard, tier and
 * viewport as its baseline. It is the Improve screen's own rule (ImproveScreen.tsx), so the overview never asks
 * for a decision that screen cannot record.
 */
function revisionsOf(baseline: ScorecardRunOut, runs: ScorecardRunOut[]): ScorecardRunOut[] {
  return runs.filter(
    (run) =>
      run.job.state === "done" &&
      run.cards.length === 1 &&
      run.cards[0].score !== null &&
      run.url === baseline.url &&
      run.scorecard_ids[0] === baseline.scorecard_ids[0] &&
      run.tier === baseline.tier &&
      run.viewport === baseline.viewport &&
      Date.parse(run.created_at) > Date.parse(baseline.created_at),
  );
}

function nextItems(records: Records, runs: ScorecardRunOut[], scores: ScoreTile[], pages: PageTile[]): NextItem[] {
  const open = records.loops.filter((loop) => !loop.outcome);
  const loops = open.map((loop) => {
    const baseline = runs.find((run) => run.id === loop.baseline) ?? null;
    return { loop, baseline, revision: baseline ? (revisionsOf(baseline, runs)[0] ?? null) : null };
  });
  // A loop is already the work on its baseline's card and page, so that score is not offered a second time.
  const inLoop = new Set(
    loops.flatMap(({ baseline }) => (baseline?.cards[0] ? [`${baseline.cards[0].lineage} ${pageKey(baseline)}`] : [])),
  );
  const weakest = scores
    .filter((tile): tile is ScoreTile & { latest: CardScore } => tile.latest !== null && tile.latest.score < STRONG)
    .filter((tile) => !inLoop.has(`${tile.latest.card.lineage} ${pageKey(tile.latest.run)}`))
    .sort((a, b) => a.latest.score - b.latest.score)[0];
  const cardsOf = (persona: PersonaOut) =>
    scores.filter((tile) => tile.card.source_personas.some((source) => source.persona_id === persona.id));
  return [
    ...runs.filter((run) => isActive(run.job.state)).map((run) => ({ kind: "scoring" as const, run })),
    ...records.optimizations
      .filter((optimization) => isActive(optimization.job.state))
      .map((optimization) => ({ kind: "optimizing" as const, optimization })),
    ...loops.flatMap(({ loop, baseline, revision }) =>
      baseline && revision ? [{ kind: "decide" as const, loop, baseline, revision }] : [],
    ),
    ...loops.flatMap(({ loop, baseline, revision }) =>
      revision ? [] : [{ kind: "rescore" as const, loop, baseline }],
    ),
    ...(weakest ? [{ kind: "weakest" as const, tile: weakest }] : []),
    ...pages
      .filter((page) => page.run.job.state === "failed")
      .map((page) => ({ kind: "failed" as const, run: page.run })),
    ...records.personas
      .filter((persona) => !persona.researched_at && !(persona.research_job && isActive(persona.research_job.state)))
      .map((persona) => ({ kind: "research" as const, persona })),
    ...records.personas
      .filter((persona) => persona.researched_at && cardsOf(persona).length === 0)
      .map((persona) => ({ kind: "scorecard" as const, persona })),
  ];
}

export function overviewOf(records: Records): Overview {
  const runs = newestFirst(records.runs);
  const all = cardScores(runs);
  const cards = records.cards.filter((card) => !card.archived);

  const tiles = cards.map((card) => ({ card, ...latestAndPrevious(all, card.lineage) }));
  // Scored cards lead, the most recently scored first; cards waiting for a score keep the listing's order after.
  const scores = [
    ...tiles
      .filter((tile) => tile.latest)
      .sort((a, b) => Date.parse(b.latest.run.created_at) - Date.parse(a.latest.run.created_at)),
    ...tiles.filter((tile) => !tile.latest),
  ];

  // A scorecard belongs to each persona it was built from, so one card can sit under several of them.
  const panel = records.personas.map((persona) => {
    const own = scores.filter((tile) => tile.card.source_personas.some((source) => source.persona_id === persona.id));
    const weakest = own
      .filter((tile) => tile.latest)
      .reduce<ScoreTile | null>(
        (low, tile) => (low?.latest && low.latest.score <= tile.latest.score ? low : tile),
        null,
      );
    return { persona, scores: own, weakest };
  });

  // Runs are newest first, so each page's first run is its newest and the pages come out newest first too.
  const byPage = new Map<string, ScorecardRunOut[]>();
  for (const run of runs) byPage.set(pageKey(run), [...(byPage.get(pageKey(run)) ?? []), run]);
  const pages = [...byPage].map(([key, own]) => {
    const onPage = cardScores(own);
    const lineages = [...new Set(onPage.map((entry) => entry.card.lineage))];
    return {
      key,
      name: pageLabel(own[0]),
      document: own[0].source?.kind === "document",
      run: own[0],
      scores: lineages.map((lineage) => {
        const [latest, previous = null] = onPage.filter((entry) => entry.card.lineage === lineage);
        return { latest, previous };
      }),
    };
  });

  // Each step is done by what the project holds, never ticked by hand, so the path cannot fall out of date.
  const steps: Step[] = [
    { id: "persona", done: records.personas.length > 0 },
    { id: "research", done: records.personas.some((persona) => Boolean(persona.researched_at)) },
    { id: "scorecard", done: cards.length > 0 },
    { id: "score", done: false },
  ];
  return {
    scored: all.length > 0,
    steps,
    // A scorecard needs no persona, so a project that has one is a page away from its first score.
    nextStep: cards.length > 0 ? "score" : (steps.find((step) => !step.done)?.id ?? "score"),
    active: runs.find((run) => isActive(run.job.state)) ?? null,
    next: nextItems(records, runs, scores, pages),
    scores,
    panel,
    pages,
  };
}
