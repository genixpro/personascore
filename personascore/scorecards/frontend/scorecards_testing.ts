/**
 * Sample API data for the scorecards module's tests: a scoring run at each stage, with its job, panel, capture and
 * evaluations; standalone scorecards for the library and the editor; and a stand-in for the browser tab a capture's PDF opens in. Helpers only, no tests.
 */
import { onTestFinished, vi } from "vitest";
import type {
  CardDetail,
  CardListing,
  ScoringEvidenceOut,
  CriterionResultOut,
  ScorecardEvaluationOut,
  JobOut,
  RunCardOut,
  ScoreRunDetailOut,
  ScoreRunOut,
} from "@/general/frontend/backend_api/types";

/** A finished job that cost three cents; override `state`, `stage`, `done` and `error` for the other states. */
export function job(overrides: Partial<JobOut> = {}): JobOut {
  return {
    id: "job_1",
    state: "done",
    stage: "",
    done: 3,
    total: 3,
    error: null,
    cost_usd: 0.03,
    started_at: "2026-03-07T09:00:05Z",
    finished_at: "2026-03-07T09:01:40Z",
    ...overrides,
  };
}

/** A pinned card with a completed result. */
export function runCard(overrides: Partial<RunCardOut> = {}): RunCardOut {
  return {
    scorecard_revision_id: "card_1",
    url_segment: null,
    scorecard_id: "scl_1",
    name: "Pricing page",
    revision_number: 1,
    evaluation_id: "eval_1",
    score: 62.4,
    low: 57.6,
    high: 66.2,
    error: null,
    ...overrides,
  };
}

/** One criterion's result: "relevance", scored 70 between 65 and 75, resting on page 1. */
export function criterion(overrides: Partial<CriterionResultOut> = {}): CriterionResultOut {
  return {
    criterion_id: "relevance",
    criterion_title: "Does this page speak to someone in my role, at a company like mine?",
    weight: 25,
    score: 70,
    low: 65,
    high: 75,
    page: 1,
    evidence: "The headline names product teams at growing software companies.",
    improvement: "Say what is at stake for a head of product in the first screen.",
    ...overrides,
  };
}

/**
 * A standalone evaluation with two criteria and evidence from the capture.
 */
export function evaluation(overrides: Partial<ScorecardEvaluationOut> = {}): ScorecardEvaluationOut {
  return {
    id: "eval_1",
    scorecard_revision_id: "card_1",
    model: "test-model",
    score: 64.5,
    sample_scores: [60, 64.5, 69],
    low: 60,
    high: 69,
    repeats: 3,
    criterion_results: [
      criterion(),
      criterion({
        criterion_id: "next_step",
        criterion_title: "Is the next step proportionate to a first visit?",
        weight: 10,
        score: 40.4,
        low: 35,
        high: 45,
        page: 3,
        evidence: "The only call to action is to book a demo.",
        improvement: "Offer a way to see the product working without a call.",
      }),
    ],
    error: null,
    ...overrides,
  };
}

/** A capture that worked: three frames of the project's website, none left out. */
export function capture(overrides: Partial<ScoringEvidenceOut> = {}): ScoringEvidenceOut {
  return {
    id: "evd_1",
    document_id: null,
    web_capture: {
      url: "https://acme.example",
      final_url: "https://www.acme.example/",
      viewport: "desktop",
      frames_skipped: 0,
    },
    outcome: "ok",
    detail: null,
    page_count: 3,
    pdf_sha256: null,
    created_at: "2026-03-07T09:00:20Z",
    ...overrides,
  };
}

/** A finished run of `proj_1`'s website as the list shows it; override `job` and `panel` for the other states. */
export function scoreRun(overrides: Partial<ScoreRunOut> = {}): ScoreRunOut {
  return {
    judge_id: "standard",
    passing_score: 60,
    id: "run_1",
    project_id: "proj_1",
    scoring_input: { kind: "web", url: "https://acme.example", viewport: "desktop" },
    scorecard_revision_ids: ["card_1"],
    evaluation_summaries: [runCard()],
    created_at: "2026-03-07T09:00:00Z",
    job: job(),
    ...overrides,
  };
}

/** The same finished run as its own screen loads it: with its capture and one evaluation. */
export function scoreRunDetail(overrides: Partial<ScoreRunDetailOut> = {}): ScoreRunDetailOut {
  return { ...scoreRun(), evidence: capture(), evaluations: [evaluation()], ...overrides };
}

/**
 * Stand-ins for what opening a capture's PDF needs from a browser and jsdom lacks: `window.open` (it returns
 * `tab`, a fake new tab that records where it is sent) and object URLs (`blob:capture-1`, `blob:capture-2`, ...).
 * Call in a test or `beforeEach`; the stubs are removed with the API's (api_testing.ts unstubs all globals after
 * each test).
 */
export function stubCaptureTab() {
  const tab = {
    opener: {} as unknown,
    location: { replace: vi.fn<(url: string) => void>() },
    close: vi.fn<() => void>(),
  };
  const open = vi.fn<(url: string, target: string) => typeof tab | null>(() => tab);
  let made = 0;
  const create = vi.fn<(blob: Blob) => string>(() => `blob:capture-${++made}`);
  const revoke = vi.fn<(url: string) => void>();
  vi.stubGlobal("open", open);
  // jsdom's URL has neither method, so they are set on it directly and taken off again after the test.
  Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke });
  onTestFinished(() => {
    Reflect.deleteProperty(URL, "createObjectURL");
    Reflect.deleteProperty(URL, "revokeObjectURL");
  });
  return { tab, open, create, revoke };
}

/** A stand-in for a drawn avatar: the shape of the address the API sends, with four bytes for the picture. */
export const AVATAR = "data:image/webp;base64,V0VCUA==";

/**
 * A card in the library: "Pricing page", judged by the whole panel, three questions, version 1. It has no avatar
 * and none was asked for; pass `avatar: AVATAR` for one that is drawn, or an `avatar_job` for one under way.
 */
export function cardListing(overrides: Partial<CardListing> = {}): CardListing {
  return {
    scorecard_id: overrides.scorecard_id ?? "scl_1",
    scorecard_revision_id: overrides.scorecard_revision_id ?? "card_1",
    current_revision_id: overrides.scorecard_revision_id ?? "card_1",
    revision_number: overrides.revision_number ?? 1,
    url_segment: overrides.scorecard_revision_id ?? "card_1",
    name: "Pricing page",
    description: null,
    shared_versions: [],
    authoring_source: { kind: "none", persona_ids: [] },
    source_personas: [],
    committee_name: null,
    origin: "template",
    template: "first_impression",
    criteria_count: 3,
    archived: false,
    created_at: "2026-03-07T09:00:00Z",
    avatar: null,
    avatar_job: null,
    last_score: null,
    ...overrides,
  };
}

/** The current revision of a card judged by one persona, Founder, with one question on a three-point scale. */
export function cardDetail(overrides: Partial<CardDetail> = {}): CardDetail {
  return {
    ...cardListing({
      name: "First impression",
      authoring_source: { kind: "personas", persona_ids: ["per_1"] },
      source_personas: [{ persona_ref: null, persona_id: "per_1", name: "Founder", color: "coral", character: null }],
      criteria_count: 1,
    }),
    current_revision_id: overrides.current_revision_id ?? overrides.scorecard_revision_id ?? "card_1",
    scorecard_revision_id: overrides.scorecard_revision_id ?? "card_1",
    revision_number: overrides.revision_number ?? 1,
    url_segment: overrides.scorecard_revision_id ?? "card_1",
    persona_name: "Founder",
    character: null,
    criteria: [
      {
        id: "proof",
        title: "Is there proof for my top concern?",
        weight: 1,
        anchors: [
          { score: 0, text: "None." },
          { score: 50, text: "Some." },
          { score: 100, text: "Specific proof." },
        ],
      },
    ],
    ...overrides,
  };
}
