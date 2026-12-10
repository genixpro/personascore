/**
 * What the project overview makes of a project's records (docs/design/project-overview.md): whether the project
 * has a score yet and the steps towards one, what needs the founder next in a fixed order, and the latest scores
 * grouped three ways. It only reads the lists the screen has already loaded, so it is plain data in, plain data
 * out, and the screen draws what it returns.
 */
import type {
  CardListing,
  ImprovementOut,
  JobOut,
  PersonaOut,
  RunCardOut,
  ScoreRunOut,
} from "@/general/frontend/backend_api/types";
import { isActive } from "@/general/frontend/ui/display/JobProgress";
import { pageName, sameScoringInput } from "@/scorecards/frontend/format";

/** The project's lists, as the API returns them. */
export interface Records {
  personas: PersonaOut[];
  scorecards: CardListing[];
  runs: ScoreRunOut[];
  improvements: ImprovementOut[];
}

/** One scorecard's finished score in one run. */
export interface ScorecardScore {
  run: ScoreRunOut;
  summary: RunCardOut;
  score: number;
  low: number | null;
  high: number | null;
}

/** A scorecard with its latest score and the one before it on the same page, for the change between them. */
export interface ScoreTile {
  scorecard: CardListing;
  latest: ScorecardScore | null;
  previous: ScorecardScore | null;
}

/** A persona with the scorecards built from them; `weakest` is the lowest of their latest scores. */
export interface PersonaTile {
  persona: PersonaOut;
  scores: ScoreTile[];
  weakest: ScoreTile | null;
}

/** A page or document the Judge has graded: its newest run of any state, and each card's latest score on it. */
export interface PageTile {
  key: string;
  name: string;
  document: boolean;
  run: ScoreRunOut;
  scores: { latest: ScorecardScore; previous: ScorecardScore | null }[];
}

export type StepId = "persona" | "research" | "scorecard" | "score";

/** A step towards the first score, done by what the project holds. */
export interface Step {
  id: StepId;
  done: boolean;
}

/** One thing that needs the founder. The order of the kinds here is the order they are offered in. */
export type NextItem =
  | { kind: "scoring"; run: ScoreRunOut }
  | { kind: "writing"; improvement: ImprovementOut; job: JobOut }
  | { kind: "decide"; improvement: ImprovementOut; starting: ScoreRunOut; latest: ScoreRunOut }
  | { kind: "rescore"; improvement: ImprovementOut; starting: ScoreRunOut | null }
  | { kind: "weakest"; tile: ScoreTile & { latest: ScorecardScore } }
  | { kind: "failed"; run: ScoreRunOut }
  | { kind: "research"; persona: PersonaOut }
  | { kind: "scorecard"; persona: PersonaOut };

export interface Overview {
  /** Whether any run has finished with a score. Until one has, the overview shows the steps instead. */
  scored: boolean;
  steps: Step[];
  nextStep: StepId;
  /** The newest run still working, for a project waiting on its first score. */
  active: ScoreRunOut | null;
  next: NextItem[];
  scores: ScoreTile[];
  personas: PersonaTile[];
  pages: PageTile[];
}

/** A latest score at or above this needs no work, so it is not offered as the weakest. */
const STRONG = 90;

/** What tells two graded things apart: a document by its upload, a web page by its address. */
function pageKey(run: ScoreRunOut): string {
  const { scoring_input: input } = run;
  return input.kind === "document" ? `document:${input.document_id}` : `web:${input.url}`;
}

/** A graded page's name as a founder reads it: the file's name, or the address without its scheme. */
export function pageLabel(run: ScoreRunOut): string {
  const { scoring_input: input } = run;
  return input.kind === "document" ? input.filename : pageName(input.url);
}

function newestFirst(runs: ScoreRunOut[]): ScoreRunOut[] {
  return [...runs].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
}

/** Every finished card score in the given runs, in the runs' order. */
function scorecardScores(runs: ScoreRunOut[]): ScorecardScore[] {
  return runs.flatMap((run) =>
    run.job.state === "done"
      ? run.evaluation_summaries.flatMap((summary) =>
          summary.score === null ? [] : [{ run, summary, score: summary.score, low: summary.low, high: summary.high }],
        )
      : [],
  );
}

/** A card's latest score among `scores` (newest first), and the one before it on the same page. */
function latestAndPrevious(scores: ScorecardScore[], scorecardId: string) {
  const own = scores.filter((entry) => entry.summary.scorecard_id === scorecardId);
  const latest = own[0] ?? null;
  const previous = latest ? (own.slice(1).find((entry) => pageKey(entry.run) === pageKey(latest.run)) ?? null) : null;
  return { latest, previous };
}

/**
 * The later scores an open You revise improvement could use as new versions, newest first. Apply the Improve
 * screen's matching rules for the scoring input, scorecard revision and Judge.
 */
function laterVersionsOf(baseline: ScoreRunOut, runs: ScoreRunOut[]): ScoreRunOut[] {
  return runs.filter(
    (run) =>
      run.job.state === "done" &&
      run.evaluation_summaries.length === 1 &&
      run.evaluation_summaries[0].score !== null &&
      sameScoringInput(run.scoring_input, baseline.scoring_input) &&
      run.scorecard_revision_ids[0] === baseline.scorecard_revision_ids[0] &&
      run.judge_id === baseline.judge_id &&
      (!run.judge || !baseline.judge || JSON.stringify(run.judge) === JSON.stringify(baseline.judge)) &&
      Date.parse(run.created_at) > Date.parse(baseline.created_at),
  );
}

function nextItems(records: Records, runs: ScoreRunOut[], scores: ScoreTile[], pages: PageTile[]): NextItem[] {
  const open = records.improvements.filter((item) => item.mode === "human" && !item.decision);
  const revising = open.map((improvement) => {
    const starting = runs.find((run) => run.id === improvement.starting_version_id) ?? null;
    return { improvement, starting, latest: starting ? (laterVersionsOf(starting, runs)[0] ?? null) : null };
  });
  // An open improvement is already the work on its starting score's card and page, so that score is not offered
  // a second time.
  const inImprovement = new Set(
    revising.flatMap(({ starting }) =>
      starting?.evaluation_summaries[0]
        ? [`${starting.evaluation_summaries[0].scorecard_id} ${pageKey(starting)}`]
        : [],
    ),
  );
  const writing = records.improvements.flatMap((improvement) => {
    const job = improvement.ai?.job;
    return job && isActive(job.state) ? [{ kind: "writing" as const, improvement, job }] : [];
  });
  const weakest = scores
    .filter(
      (tile): tile is ScoreTile & { latest: ScorecardScore } => tile.latest !== null && tile.latest.score < STRONG,
    )
    .filter((tile) => !inImprovement.has(`${tile.latest.summary.scorecard_id} ${pageKey(tile.latest.run)}`))
    .sort((a, b) => a.latest.score - b.latest.score)[0];
  const scorecardsOf = (persona: PersonaOut) =>
    scores.filter((tile) => tile.scorecard.source_personas.some((source) => source.persona_id === persona.id));
  return [
    ...runs.filter((run) => isActive(run.job.state)).map((run) => ({ kind: "scoring" as const, run })),
    ...writing,
    ...revising.flatMap(({ improvement, starting, latest }) =>
      starting && latest ? [{ kind: "decide" as const, improvement, starting, latest }] : [],
    ),
    ...revising.flatMap(({ improvement, starting, latest }) =>
      latest ? [] : [{ kind: "rescore" as const, improvement, starting }],
    ),
    ...(weakest ? [{ kind: "weakest" as const, tile: weakest }] : []),
    ...pages
      .filter((page) => page.run.job.state === "failed")
      .map((page) => ({ kind: "failed" as const, run: page.run })),
    ...records.personas
      .filter((persona) => !persona.researched_at && !(persona.research_job && isActive(persona.research_job.state)))
      .map((persona) => ({ kind: "research" as const, persona })),
    ...records.personas
      .filter((persona) => persona.researched_at && scorecardsOf(persona).length === 0)
      .map((persona) => ({ kind: "scorecard" as const, persona })),
  ];
}

export function overviewOf(records: Records): Overview {
  const runs = newestFirst(records.runs);
  const all = scorecardScores(runs);
  const scorecards = records.scorecards.filter((scorecard) => !scorecard.archived);

  const tiles = scorecards.map((scorecard) => ({ scorecard, ...latestAndPrevious(all, scorecard.scorecard_id) }));
  // Scored cards lead, the most recently scored first; cards waiting for a score keep the listing's order after.
  const scores = [
    ...tiles
      .filter((tile) => tile.latest)
      .sort((a, b) => Date.parse(b.latest.run.created_at) - Date.parse(a.latest.run.created_at)),
    ...tiles.filter((tile) => !tile.latest),
  ];

  // A scorecard belongs to each persona it was built from, so one card can sit under several of them.
  const personas = records.personas.map((persona) => {
    const own = scores.filter((tile) =>
      tile.scorecard.source_personas.some((source) => source.persona_id === persona.id),
    );
    const weakest = own
      .filter((tile) => tile.latest)
      .reduce<ScoreTile | null>(
        (low, tile) => (low?.latest && low.latest.score <= tile.latest.score ? low : tile),
        null,
      );
    return { persona, scores: own, weakest };
  });

  // Runs are newest first, so each page's first run is its newest and the pages come out newest first too.
  const byPage = new Map<string, ScoreRunOut[]>();
  for (const run of runs) byPage.set(pageKey(run), [...(byPage.get(pageKey(run)) ?? []), run]);
  const pages = [...byPage].map(([key, own]) => {
    const onPage = scorecardScores(own);
    const scorecardIds = [...new Set(onPage.map((entry) => entry.summary.scorecard_id))];
    return {
      key,
      name: pageLabel(own[0]),
      document: own[0].scoring_input.kind === "document",
      run: own[0],
      scores: scorecardIds.map((scorecardId) => {
        const [latest, previous = null] = onPage.filter((entry) => entry.summary.scorecard_id === scorecardId);
        return { latest, previous };
      }),
    };
  });

  // Each step is done by what the project holds, never ticked by hand, so the path cannot fall out of date.
  const steps: Step[] = [
    { id: "persona", done: records.personas.length > 0 },
    { id: "research", done: records.personas.some((persona) => Boolean(persona.researched_at)) },
    { id: "scorecard", done: scorecards.length > 0 },
    { id: "score", done: false },
  ];
  return {
    scored: all.length > 0,
    steps,
    // A scorecard needs no persona, so a project that has one is a page away from its first score.
    nextStep: scorecards.length > 0 ? "score" : (steps.find((step) => !step.done)?.id ?? "score"),
    active: runs.find((run) => isActive(run.job.state)) ?? null,
    next: nextItems(records, runs, scores, pages),
    scores,
    personas,
    pages,
  };
}
