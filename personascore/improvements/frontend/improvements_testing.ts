/**
 * Sample API data for Improve's tests: ready-made formats, improvements of both kinds at each stage, and versions
 * with their scorecards' notes. Helpers only, no tests.
 */
import type {
  AiQuoteOut,
  FormatField,
  ContentFormatTemplateOut,
  VersionEvaluation,
  ImprovementDetailOut,
  ImprovementOut,
  JobOut,
  VersionOut,
} from "@/general/frontend/backend_api/types";

/** A hero's two fields as the server sends them, each with its key. */
export const HERO_FIELDS: FormatField[] = [
  { key: "headline", label: "Headline", kind: "text", instructions: "The one promise.", max_length: 60 },
  { key: "subheadline", label: "Subheadline", kind: "text", max_length: 140 },
];

/** A pricing table: a group that takes two to three plans, each with a name, a whole price and a billing period. */
export const PRICING_FIELDS: FormatField[] = [
  {
    key: "plans",
    label: "Plans",
    kind: "group",
    repeat: { at_least: 2, at_most: 3 },
    fields: [
      { key: "name", label: "Name", kind: "text", max_length: 20 },
      { key: "price", label: "Price", kind: "number", minimum: 0, maximum: 999, whole: true },
      { key: "billed", label: "Billed", kind: "choice", choices: ["Monthly", "Yearly"] },
      { key: "popular", label: "Most popular", kind: "yes_no" },
    ],
  },
];

/** The ready-made formats a test offers: plain text, a hero and a search ad with platform limits. */
export function templates(): ContentFormatTemplateOut[] {
  const base = { description: "", limits_note: "" };
  return [
    {
      ...base,
      id: "plain_text",
      name: "Plain text",
      use: "Any single piece of writing.",
      limits: "none",
      fields: [{ key: "text", label: "Text", kind: "text", long: true }],
    },
    {
      ...base,
      id: "hero",
      name: "Hero",
      use: "The headline and subheadline at the top of a page.",
      limits: "suggested",
      limits_note: "These lengths are our suggestion.",
      fields: HERO_FIELDS,
    },
  ];
}

/** A job in progress on its seventh grading of thirteen; override `state` for the other states. */
export function job(overrides: Partial<JobOut> = {}): JobOut {
  return {
    id: "job_1",
    state: "running",
    stage: "Round 1 of 2: judging 4 versions",
    done: 7,
    total: 13,
    error: null,
    cost_usd: 0.01,
    started_at: "2026-03-07T09:00:05Z",
    finished_at: null,
    ...overrides,
  };
}

/** A quick AI improvement of a hero, in its first round, judged with one scorecard. */
export function improvement(
  overrides: Partial<ImprovementOut> = {},
  ai: Partial<NonNullable<ImprovementOut["ai"]>> = {},
): ImprovementOut {
  return {
    id: "imp_1",
    project_id: "proj_1",
    mode: "ai",
    name: "Home page hero",
    goal: "Make a head of product read on.",
    scorecards: [{ scorecard_revision_id: "card_1", name: "First impression" }],
    starting_version_id: null,
    starting_score: null,
    best_version_id: null,
    best_score: null,
    version_count: 0,
    decision: null,
    created_at: "2026-03-07T09:00:00Z",
    ai: {
      format_name: "Hero",
      size: "quick",
      rounds: 2,
      rounds_done: 0,
      final_check_completed: false,
      job: job(),
      ...ai,
    },
    ...overrides,
  };
}

/** A You revise improvement of the pricing page, started from a score of 54, with no new version yet. */
export function revised(overrides: Partial<ImprovementOut> = {}): ImprovementOut {
  return improvement({
    id: "imp_2",
    mode: "human",
    name: "Clarify pricing",
    goal: "Make pricing clear to procurement.",
    starting_version_id: "run_1",
    starting_score: 54,
    ai: null,
    ...overrides,
  });
}

/** One grading with the scorecard: two questions, each with what was noticed and what would improve it. */
export function grading(overrides: Partial<VersionEvaluation> = {}): VersionEvaluation {
  return {
    scorecard_revision_id: "card_1",
    check: 1,
    score: 72,
    criterion_results: [
      {
        criterion_id: "relevance",
        criterion_title: "Does it speak to my problem?",
        score: 80,
        evidence: "It names shop owners.",
        improvement: "Say what the numbers are for.",
      },
      {
        criterion_id: "proof",
        criterion_title: "Is there proof?",
        score: 64,
        evidence: "No proof is given.",
        improvement: "Add a figure a shop owner would trust.",
      },
    ],
    ...overrides,
  };
}

/** A written hero from round one, judged twice: 72, between 70 and 74. */
export function version(overrides: Partial<VersionOut> = {}): VersionOut {
  return {
    id: "ver_1",
    round: 1,
    origin: "fresh",
    parent_ids: [],
    label: "Leads with the daily habit",
    content: { headline: "Know your shop's numbers by nine", subheadline: "Set up in an afternoon." },
    score: 72,
    low: 70,
    high: 74,
    checks: 2,
    created_at: "2026-03-07T09:02:00Z",
    gradings: [grading(), grading({ check: 2, score: 74 })],
    ...overrides,
  };
}

/** The founder's own hero, judged twice: 42, between 40 and 44. */
export function ownVersion(overrides: Partial<VersionOut> = {}): VersionOut {
  return version({
    id: "ver_own",
    round: 0,
    origin: "starting",
    label: "Your version",
    content: { headline: "Analytics for shops", subheadline: "See your numbers." },
    score: 42,
    low: 40,
    high: 44,
    gradings: [grading({ score: 40 }), grading({ check: 2, score: 44 })],
    ...overrides,
  });
}

/** A finished AI improvement whose best version beat the founder's by more than the noise between two gradings. */
export function finished(overrides: Partial<ImprovementDetailOut> = {}): ImprovementDetailOut {
  return {
    ...improvement(
      {
        best_version_id: "ver_1",
        best_score: 72,
        starting_version_id: "ver_own",
        starting_score: 42,
        version_count: 2,
      },
      {
        rounds_done: 2,
        final_check_completed: true,
        job: job({ state: "done", stage: "", done: 13, finished_at: "2026-03-07T09:04:00Z" }),
      },
    ),
    fields: HERO_FIELDS,
    versions: [
      version(),
      version({
        id: "ver_2",
        round: 2,
        origin: "refined",
        parent_ids: ["ver_1"],
        label: "Leads with the cost of guessing",
        content: { headline: "Stop guessing what sold", subheadline: "Yesterday's sales, sorted." },
        score: 61,
        low: 61,
        high: 61,
        checks: 1,
        gradings: [grading({ score: 61 })],
      }),
      ownVersion(),
    ],
    outcome: "better",
    ...overrides,
  };
}

/** A scored page as a You revise version: run_1 is the starting score, later runs are new versions. */
export function scoredPage(overrides: Partial<VersionOut> = {}): VersionOut {
  return {
    id: "run_1",
    round: 0,
    origin: "starting",
    parent_ids: [],
    label: "https://acme.example/pricing",
    content: null,
    score: 54,
    low: 54,
    high: 54,
    checks: 1,
    created_at: "2026-03-07T09:00:00Z",
    gradings: [],
    ...overrides,
  };
}

/** A You revise improvement as its screen reads it, with one new version that scored 71. */
export function revisedDetail(overrides: Partial<ImprovementDetailOut> = {}): ImprovementDetailOut {
  return {
    ...revised({ best_version_id: "run_2", best_score: 71, version_count: 1 }),
    fields: [],
    versions: [
      scoredPage({ id: "run_2", origin: "revised", score: 71, low: 71, high: 71, created_at: "2026-03-08T09:00:00Z" }),
      scoredPage(),
    ],
    outcome: null,
    ...overrides,
  };
}

/** A quote for a standard AI improvement with one scorecard: 18 gradings, affordable. */
export function quote(overrides: Partial<AiQuoteOut> = {}): AiQuoteOut {
  return {
    id: "quote_1",
    maximum_credits: "18",
    shortfall_credits: "0",
    workspace_id: "workspace_1",
    gradings: 18,
    scorecards: 1,
    versions: 15,
    rounds: 3,
    ...overrides,
  };
}
