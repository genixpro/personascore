/**
 * Sample API data for the personas module's tests: a persona as the list sends it, a research run's job at each
 * stage, and a persona with research (claims, the sources behind them and the searches run). Helpers only, no tests.
 */
import type {
  ClaimOut,
  JobOut,
  PersonaDetailOut,
  PersonaOut,
  ResearchReportOut,
  SourceOut,
} from "@/general/frontend/backend_api/types";

/** A persona in `proj_1` that has never been researched, every other field filled in; override what the test is about. */
export function persona(overrides: Partial<PersonaOut> = {}): PersonaOut {
  return {
    id: "pers_1",
    project_id: "proj_1",
    character: { first_name: "Jim", portrait: "data:image/webp;base64,V0VCUA==" },
    character_job: null,
    persona_color: "coral",
    favorited: false,
    name: "Head of Product",
    segment: "20 to 80 person B2B software companies",
    description: "Owns the roadmap and worries about shipping the wrong thing.",
    buying_role: "evaluator",
    default_committee_weight: 2,
    research_modules: ["role", "pains", "triggers", "objections"],
    created_at: "2026-03-06T10:00:00Z",
    copied_from_listing_id: null,
    researched_at: null,
    research_job: null,
    ...overrides,
  };
}

/** A research run's job that finished both of its steps; override `state`, `stage`, `done` and `error` for the rest. */
export function researchJob(overrides: Partial<JobOut> = {}): JobOut {
  return {
    id: "job_1",
    state: "done",
    stage: "",
    done: 2,
    total: 2,
    error: null,
    cost_usd: 0.12,
    started_at: "2026-03-08T14:00:05Z",
    finished_at: "2026-03-08T14:00:40Z",
    ...overrides,
  };
}

/** A page research cites: a forum thread where people in the role speak for themselves. */
export function source(overrides: Partial<SourceOut> = {}): SourceOut {
  return {
    id: "src_1",
    url: "https://www.reddit.com/r/ProductManagement/comments/1/dashboards",
    domain: "reddit.com",
    title: "What does your dashboard look like?",
    kind: "practitioner_account",
    ...overrides,
  };
}

/** One thing research says about the persona: a pain, backed first-hand by `src_1`. */
export function claim(overrides: Partial<ClaimOut> = {}): ClaimOut {
  return {
    id: "claim_1",
    kind: "pain",
    statement: "Dashboards get built and then nobody acts on them.",
    source_ids: ["src_1"],
    backing: "first_hand",
    ...overrides,
  };
}

/**
 * What one research run found: a role summary resting on two sources, one claim of each kind with a source (two
 * first-hand, one from another kind of page), one claim with no source at all, three sources (the last known only
 * by its site) and two searches.
 */
export function research(overrides: Partial<ResearchReportOut> = {}): ResearchReportOut {
  return {
    id: "res_1",
    created_at: "2026-03-08T14:00:40Z",
    model: "test-model",
    role_summary: "Owns the roadmap and reports product health to the founders.",
    role_source_ids: ["src_1", "src_2"],
    demographics: null,
    researched_modules: ["role", "pains", "triggers", "objections"],
    claims: [
      claim(),
      claim({
        id: "claim_2",
        kind: "trigger",
        statement: "A board meeting is coming and the founders want adoption numbers.",
        source_ids: ["src_1", "src_3"],
      }),
      claim({
        id: "claim_3",
        kind: "objection",
        statement: "Pricing that starts cheap and climbs with usage.",
        source_ids: ["src_2"],
        backing: "cited",
      }),
      claim({
        id: "claim_4",
        kind: "pain",
        statement: "Engineers resent every hour spent on tracking code.",
        source_ids: [],
        backing: "none",
      }),
    ],
    sources: [
      source(),
      source({
        id: "src_2",
        url: "https://pricing.example/analytics",
        domain: "pricing.example",
        title: "",
        kind: "other",
      }),
      source({ id: "src_3", url: null, domain: "g2.com", title: "", kind: "practitioner_account" }),
    ],
    searches: ["head of product dashboards nobody uses", "product analytics pricing overage"],
    ...overrides,
  };
}

/** One persona as its own screen loads it. Never researched unless `research` (and the rest) is passed. */
export function personaDetail(overrides: Partial<PersonaDetailOut> = {}): PersonaDetailOut {
  return { ...persona(), research: null, ...overrides };
}

/** A persona whose research finished: the sample research above, its date on the persona and the finished job. */
export function researchedPersona(overrides: Partial<PersonaDetailOut> = {}): PersonaDetailOut {
  const found = overrides.research ?? research();
  return personaDetail({ researched_at: found.created_at, research_job: researchJob(), research: found, ...overrides });
}
