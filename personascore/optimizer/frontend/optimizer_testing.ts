/**
 * Sample API data for the optimizer's tests: ready-made formats, an optimization at each stage with its job, and
 * candidates with their scorecards' notes. Helpers only, no tests.
 */
import type {
  OptimizationCandidateOut,
  FormatField,
  ContentFormatTemplateOut,
  CandidateEvaluation,
  JobOut,
  ContentOptimizationDetailOut,
  ContentOptimizationOut,
  ContentOptimizationQuoteOut,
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
    stage: "Round 1 of 2: judging 4 candidates",
    done: 7,
    total: 13,
    error: null,
    cost_usd: 0.01,
    started_at: "2026-03-07T09:00:05Z",
    finished_at: null,
    ...overrides,
  };
}

/** A quick optimization of a hero, in its first round, judged with one scorecard. */
export function optimization(overrides: Partial<ContentOptimizationOut> = {}): ContentOptimizationOut {
  return {
    id: "opt_1",
    project_id: "proj_1",
    name: "Home page hero",
    goal: "Make a head of product read on.",
    format_name: "Hero",
    size: "quick",
    rounds: 2,
    rounds_done: 0,
    final_check_completed: false,
    scorecards: [{ scorecard_revision_id: "card_1", name: "First impression" }],
    best_candidate_id: null,
    best_score: null,
    baseline_candidate_id: null,
    created_at: "2026-03-07T09:00:00Z",
    job: job(),
    ...overrides,
  };
}

/** One grading with the scorecard: two questions, each with what was noticed and what would improve it. */
export function grading(overrides: Partial<CandidateEvaluation> = {}): CandidateEvaluation {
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

/** A candidate hero from round one, judged twice: 72, between 70 and 74. */
export function candidate(overrides: Partial<OptimizationCandidateOut> = {}): OptimizationCandidateOut {
  return {
    id: "cand_1",
    round: 1,
    origin: "fresh",
    parent_ids: [],
    idea: "Leads with the daily habit",
    content: { headline: "Know your shop's numbers by nine", subheadline: "Set up in an afternoon." },
    score: 72,
    low: 70,
    high: 74,
    checks: 2,
    gradings: [grading(), grading({ check: 2, score: 74 })],
    ...overrides,
  };
}

/** The founder's own hero, judged twice: 42, between 40 and 44. */
export function ownVersion(overrides: Partial<OptimizationCandidateOut> = {}): OptimizationCandidateOut {
  return candidate({
    id: "cand_own",
    round: 0,
    origin: "starting",
    idea: "Your version",
    content: { headline: "Analytics for shops", subheadline: "See your numbers." },
    score: 42,
    low: 40,
    high: 44,
    gradings: [grading({ score: 40 }), grading({ check: 2, score: 44 })],
    ...overrides,
  });
}

/** A finished optimization whose best candidate beat the founder's version by more than the noise between two gradings. */
export function finished(overrides: Partial<ContentOptimizationDetailOut> = {}): ContentOptimizationDetailOut {
  return {
    ...optimization({
      rounds_done: 2,
      final_check_completed: true,
      best_candidate_id: "cand_1",
      best_score: 72,
      baseline_candidate_id: "cand_own",
      job: job({ state: "done", stage: "", done: 13, finished_at: "2026-03-07T09:04:00Z" }),
    }),
    fields: HERO_FIELDS,
    candidates: [
      candidate(),
      candidate({
        id: "cand_2",
        round: 2,
        origin: "refined",
        parent_ids: ["cand_1"],
        idea: "Leads with the cost of guessing",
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

/** A quote for a standard optimization with one scorecard: 18 gradings, affordable. */
export function quote(overrides: Partial<ContentOptimizationQuoteOut> = {}): ContentOptimizationQuoteOut {
  return {
    id: "quote_1",
    maximum_credits: "18",
    shortfall_credits: "0",
    workspace_id: "workspace_1",
    gradings: 18,
    scorecards: 1,
    candidates: 15,
    rounds: 3,
    ...overrides,
  };
}
