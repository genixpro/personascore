/**
 * Generated from the API's OpenAPI spec by personascore/general/backend/api/typescript.py. Do not edit.
 * Regenerate with `pscore generate api-types` after changing personascore/general/backend/api/schemas.py.
 */

/** One line of the billing history: credits added to the workspace, or one job and what it cost. */
export interface Activity {
  /** Ledger position of the row's first entry; pass it as `before` for older rows. */
  sequence: number;
  /** Granted credits, a pack purchase, or a job. */
  kind: "grant" | "purchase" | "job";
  /** When the credits were added or the job reserved them. */
  created_at: string;
  /** Net change to the balance: added credits, a finished job's cost, or a running job's hold. */
  credit_change: string;
  /** False while a job still holds its reservation; true for everything else. */
  settled: boolean;
  /** Whether this grant is the workspace's starter credits. */
  starter?: boolean;
  /** Scores a finished job returned because less was delivered. */
  returned_credits?: string;
  /** Whether the job used the workspace's free research. */
  free?: boolean;
  /** The job, for job rows. */
  job_id?: string | null;
  /** What the job did, when its quote is known. */
  action?: "score" | "research" | "improve" | null;
  /** What it was done to: the page address scored or the persona researched, by name. */
  subject?: string | null;
  /** The project the job ran in. */
  project_id?: string | null;
  /** That project's name, unless it has been deleted. */
  project_name?: string | null;
}

/** A public URL component and the database identity used by the browser's live cache. */
export interface AddressIdentity {
  /** Canonical URL segment. */
  segment: string;
  /** Identity for app requests and subscriptions. */
  id: string;
}

/** The selected workspace reach and grants for a pending browser request. */
export interface AgentApproval {
  /** Integration name shown to workspace owners. */
  name: string;
  /** The single project this credential can reach. */
  project_id?: string | null;
  /** Explicitly allow access across this workspace. */
  workspace_wide?: boolean;
  /** Allowed operations. */
  grants?: AgentGrant[];
  /** Lifetime in days from issuance. */
  expires_in_days?: number;
  /** Single-use pending consent request. */
  ticket: string;
}

export type AgentGrant = Grant | "team" | "billing" | "credentials";

/** The canonical MCP endpoint and this workspace's revocable connections. */
export interface AgentInventory {
  /** Paste this URL into the MCP client. */
  endpoint: string;
  /** Active and past workspace authorizations. */
  connections: KeyInfo[];
}

/** Sample standard deviation in score points across successful gradings. */
export interface Agreement {
  /** Number of successful gradings. */
  samples: number;
  /** Sample standard deviation in score points. */
  sd: number;
  /** Five ordered levels from very low to very high. */
  level: 1 | 2 | 3 | 4 | 5;
}

/** What the founder asked for in the wizard: everything an improvement is started from. */
export interface AiImprovementRequest {
  /** The wizard's id for this request. */
  request_id: string;
  /** What to call the improvement: "Home page hero". */
  name: string;
  /** What the content should achieve, in the founder's words. */
  goal?: string;
  /** The format every version must fit. */
  format: ContentFormatDefinition;
  /** The scorecards that judge the versions. */
  scorecard_revision_ids: string[];
  /** How much work to do. */
  size?: ImprovementSize;
  /** The founder's current version, scored beside the versions; null for none. */
  starting?: Record<string, JsonValue> | null;
  /** The quote the founder confirmed. */
  quote_id?: string | null;
}

/** What an AI writes improvement was asked to do and how far it has got. */
export interface AiProgressOut {
  /** The name of the format its versions fit. */
  format_name: string;
  /** How much work was asked for. */
  size: ImprovementSize;
  /** How many rounds it writes. */
  rounds: number;
  /** How many rounds are written and judged. */
  rounds_done: number;
  /** Whether the final check has run, so the best is confirmed. */
  final_check_completed: boolean;
  /** How far its work has got; none for one run in a terminal. */
  job: JobOut | null;
}

/** The most an improvement can cost, shown before it starts. Gradings not delivered are given back. */
export interface AiQuoteOut {
  /** Single-use quote id, sent back when starting. */
  id: string;
  /** The most it can cost, in credits. */
  maximum_credits: string;
  /** How many more credits the workspace needs to start it. */
  shortfall_credits: string;
  /** The workspace that owns the balance. */
  workspace_id: string;
  /** How many gradings that is: one per version, scorecard and check. */
  gradings: number;
  /** How many scorecards grade each version. */
  scorecards: number;
  /** How many new versions will be written at most. */
  versions: number;
  /** How many rounds they are written in. */
  rounds: number;
}

/** What an improvement's price depends on. */
export interface AiQuoteRequest {
  /** The scorecards that would judge the versions. */
  scorecard_revision_ids: string[];
  /** How much work to do. */
  size?: ImprovementSize;
  /** Whether the founder's own version is scored too. */
  has_starting?: boolean;
}

/** The body of POST /api/projects/{project_id}/product/analysis. */
export interface AnalysisCreate {
  /** The website to read. Optional: the project's own website when left out. */
  url?: string | null;
}

/** What a page looks like at one point on a criterion's scale. */
export interface Anchor {
  /** The point on the 0 to 100 scale this describes. */
  score: number;
  /** What the grader would see on a page that deserves this score. */
  text: string;
}

/** S256 challenge generated by the CLI before opening the browser. */
export interface Approval {
  /** Base64url S256 challenge. */
  challenge: string;
}

/** Archive a card, or restore an archived one. */
export interface ArchiveChange {
  /** True to archive, false to restore. */
  archived: boolean;
}

/** How a researched claim is backed, decided by code from the sources the model provider tied to it. */
export type Backing = "first_hand" | "cited" | "none";

/** The part a persona plays when the product is bought. */
export type BuyingRole = "budget_owner" | "evaluator" | "user" | "gatekeeper" | "influencer";

/** Private diagnostics for one calibration round. */
export interface CalibrationAttempt {
  /** The candidate's round, starting at one. */
  round: number;
  /** The weighted meta grade, if available. */
  score?: number | null;
  /** Code checks or grading errors for this round. */
  issues?: string[];
  /** What the meta grader suggested repairing. */
  feedback?: string[];
}

/** Private provenance and outcome for a calibrated rubric revision. */
export interface CalibrationRecord {
  /** Version of the scale and code checks. */
  policy: number;
  /** Revision of the hardcoded meta scorecard. */
  rubric_version: number;
  /** How calibration ended. */
  outcome: "passed" | "fallback" | "unusable";
  /** Round used for the saved rubric, if there was one. */
  delivered_round?: number | null;
  /** Round diagnostics. */
  attempts?: CalibrationAttempt[];
}

/** How an attempt to capture a page ended. Only `ok` leaves a capture that can be graded. */
export type CaptureOutcome = "ok" | "refused" | "refused_by_robots" | "blocked" | "http_error" | "failed";

/** Everything about a scorecard a founder can set: what a new revision may change, all of it at once. */
export interface CardContent {
  /** What the card is called in the library: "Pricing page for buyers". */
  name: string;
  /** What the card judges, in the founder's words. Shown to the grader as data. */
  description?: string | null;
  /** The card's authoring source. */
  authoring_source?: ScorecardAuthoringSource;
  /** Shared authoring provenance. */
  shared_versions?: SharedPersonaVersion[];
  /** The fixed template the card started from, if any. Its visit is told to the grader. */
  template?: CardTemplate | null;
  /** The questions asked, in the order they are shown. */
  criteria: Criterion[];
  /** Hidden from the library and from scoring; its history stays. */
  archived?: boolean;
  /** Private provenance for this rubric. */
  calibration?: CalibrationRecord | null;
}

/** A new scorecard, as the wizard submits it. */
export interface CardCreate {
  /** The wizard's id for this draft, so a retried submit makes one card. */
  request_id: string;
  /** How the card was made in the wizard. */
  origin: "described" | "template";
  /** What the card is called. */
  name: string;
  /** What the card measures, in the founder's words. */
  description?: string | null;
  /** The optional source used to author the card. */
  authoring_source: ScorecardAuthoringSource;
  /** The template it started from, if any. */
  template?: CardTemplate | null;
  /** Completed calibrated draft for a described card. */
  draft_id?: string | null;
}

/** One immutable revision of a card, with its questions and a link to the current revision. */
export interface CardDetail {
  /** Stable identity shared by every revision. */
  scorecard_id: string;
  /** Exact revision represented by this response. */
  scorecard_revision_id: string;
  /** Newest revision of this scorecard. */
  current_revision_id: string;
  /** Revision number of the selected definition, starting at one. */
  revision_number: number;
  /** Canonical browser URL component. */
  url_segment: string;
  /** What the card is called. */
  name: string;
  /** What the card measures, in the founder's words; null if not given. */
  description: string | null;
  /** The optional source used to author the card. */
  authoring_source: ScorecardAuthoringSource;
  /** The personas the card names, or its committee's members, that are still in the project. */
  source_personas: SourcePersonaOut[];
  /** The name of the source committee when available. */
  committee_name: string | null;
  /** Approved versions used. */
  shared_versions: SharedPersonaVersion[];
  /** How the card's first revision was made. */
  origin: CardOrigin;
  /** The template the card started from, if any. */
  template: CardTemplate | null;
  /** How many questions the card asks. */
  criteria_count: number;
  /** Hidden from the library and from scoring. */
  archived: boolean;
  /** When this revision was written (UTC): when the card last changed. */
  created_at: string;
  /** The icon the card is recognised by, as a small square WebP data address; null until it is drawn. Every revision of a card has the same one. */
  avatar: string | null;
  /** The newest job drawing the avatar, while the card has none: under way, or failed. Null once the card has its avatar, and when none was ever asked for. */
  avatar_job: JobOut | null;
  /** The most recent usable score with any revision of the card; null if it has none. Filled in the library's list only: a card's own page reads its history from the runs. */
  last_score: LastScoreOut | null;
  /** The first named persona's name, for screens that show one persona; null if absent. */
  persona_name: string | null;
  /** The first named persona's identity, when ready. */
  character: PersonaCharacter | null;
  /** Weighted questions in grading order. */
  criteria: Criterion[];
}

/** Rename a card or publish a calibrated draft as its next revision. */
export interface CardEdit {
  /** Current revision the author started from. */
  base_scorecard_revision_id: string;
  /** New display name for a rename. */
  name?: string | null;
  /** Completed draft to publish as this revision. */
  draft_id?: string | null;
}

/** One scorecard at its current revision, as the library lists it. */
export interface CardListing {
  /** Stable identity shared by every revision. */
  scorecard_id: string;
  /** Exact revision represented by this response. */
  scorecard_revision_id: string;
  /** Newest revision of this scorecard. */
  current_revision_id: string;
  /** Revision number of the selected definition, starting at one. */
  revision_number: number;
  /** Canonical browser URL component. */
  url_segment: string;
  /** What the card is called. */
  name: string;
  /** What the card measures, in the founder's words; null if not given. */
  description: string | null;
  /** The optional source used to author the card. */
  authoring_source: ScorecardAuthoringSource;
  /** The personas the card names, or its committee's members, that are still in the project. */
  source_personas: SourcePersonaOut[];
  /** The name of the source committee when available. */
  committee_name: string | null;
  /** Approved versions used. */
  shared_versions: SharedPersonaVersion[];
  /** How the card's first revision was made. */
  origin: CardOrigin;
  /** The template the card started from, if any. */
  template: CardTemplate | null;
  /** How many questions the card asks. */
  criteria_count: number;
  /** Hidden from the library and from scoring. */
  archived: boolean;
  /** When this revision was written (UTC): when the card last changed. */
  created_at: string;
  /** The icon the card is recognised by, as a small square WebP data address; null until it is drawn. Every revision of a card has the same one. */
  avatar: string | null;
  /** The newest job drawing the avatar, while the card has none: under way, or failed. Null once the card has its avatar, and when none was ever asked for. */
  avatar_job: JobOut | null;
  /** The most recent usable score with any revision of the card; null if it has none. Filled in the library's list only: a card's own page reads its history from the runs. */
  last_score: LastScoreOut | null;
}

/** How a scorecard's first revision was made. */
export type CardOrigin = "described" | "template" | "blank" | "migrated";

/** Which fixed set of criteria a scorecard uses. Fixed criteria are what make two sites' scores comparable. */
export type CardTemplate = "first_impression";

/** Redirect destination created by Stripe. */
export interface CheckoutOut {
  /** Hosted Stripe Checkout URL. */
  url: string;
}

/** One thing research says about a persona, and the sources the provider tied to it. */
export interface Claim {
  /** The claim's id within its research. */
  id: string;
  /** What the claim is about: a pain, a trigger or an objection. */
  kind: ClaimKind;
  /** Model assessment of how strongly the evidence supports this statement or estimate. */
  confidence?: ResearchConfidence | null;
  /** The claim, in one sentence. */
  statement: string;
  /** The sources the provider tied to the statement, set by code. Empty for a hypothesis. */
  source_ids?: string[];
}

/** What a researched claim about a persona says. */
export type ClaimKind = "pain" | "trigger" | "objection" | "demographic" | "psychographic" | "tool" | "buying_step";

/** One thing research says about a persona. */
export interface ClaimOut {
  /** The claim's id within its research. */
  id: string;
  /** Which section it belongs to: a pain, a trigger, a tool and so on. */
  kind: ClaimKind;
  /** Model assessment of how strongly the evidence supports this statement or estimate. */
  confidence?: ResearchConfidence | null;
  /** The claim, in one sentence. */
  statement: string;
  /** The sources the provider tied to it. Empty for a hypothesis. */
  source_ids: string[];
  /** How it is backed: first-hand sources, other sources, or none. */
  backing: Backing;
}

/** A one-time code for the terminal's local callback. */
export interface Code {
  /** Single-use browser approval code. */
  code: string;
}

/** The body of POST /api/projects/{project_id}/committees: a new committee and who sits on it. */
export interface CommitteeCreate {
  /** What the team calls the group: "Procurement buying committee". */
  name: string;
  /** Whose judgment this group stands for. Optional. */
  description?: string;
  /** The project's personas on the committee, each once, with their authoring weights. */
  members: CommitteeMember[];
}

/** The body of PATCH /api/projects/{project_id}/committees/{committee_id}. Left-out fields keep their value. */
export interface CommitteeEdit {
  /** A new name. */
  name?: string | null;
  /** A new description; empty clears it. */
  description?: string | null;
  /** Everyone on the committee from now on, replacing the current members. */
  members?: CommitteeMember[] | null;
}

/** One persona on a committee and how much influence it has when drafting a scorecard. */
export interface CommitteeMember {
  /** The project persona or approved listing. */
  persona_ref?: PersonaReference | null;
  /** Legacy project persona input. */
  persona_id?: string | null;
  /** Relative priority of this persona's needs when drafting a scorecard, from 0 to 4. */
  authoring_weight: number;
}

/** One persona on a committee, as a member list shows it. */
export interface CommitteeMemberOut {
  /** Legacy id for a project persona. */
  persona_id: string | null;
  /** The member's common reference. */
  persona_ref: PersonaReference | null;
  /** Whether the member can inform a new scorecard. */
  available: boolean;
  /** The member's current buying role. */
  buying_role: BuyingRole | null;
  /** The persona's name. */
  name: string;
  /** Permanent color for a project persona. */
  persona_color: PersonaColor | null;
  /** Generated fictional identity, once ready. */
  character: PersonaCharacter | null;
  /** Relative priority of this persona's needs when drafting a scorecard, from 0 to 4. */
  authoring_weight: number;
}

/** A saved committee of the project's personas. */
export interface CommitteeOut {
  /** The committee's id. */
  id: string;
  /** Canonical browser URL component. */
  url_segment?: string | null;
  /** The project it belongs to. */
  project_id: string;
  /** What the team calls the group. */
  name: string;
  /** Whose judgment it stands for. Empty when not given. */
  description: string;
  /** Its personas still in the project, in order. Empty after its last persona was removed. */
  members: CommitteeMemberOut[];
  /** When it was made (UTC). */
  created_at: string;
}

/** GET /api/config: what the web app needs before sign-in. Needs no token. */
export interface ConfigOut {
  /** Human sign-in method. */
  auth_mode?: string;
  /** Workspace credit policy. */
  billing_mode?: string;
  /** Model tasks enabled by the installation. */
  features?: Record<string, boolean>;
  /** Firebase web config to sign in with. */
  firebase: FirebaseConfig;
  /** Native document intake is configured. */
  document_scoring?: boolean;
  /** This browser has a delegated Persona Score session cookie. */
  agent_session?: boolean;
  /** Local development only: when set, skip sign-in entirely and act as this email address. */
  auth_dev_user: string | null;
  /** Origin the browser opens the live event stream on; None means this same address. Set in the cloud because Firebase Hosting holds streamed responses back until they end. */
  events_origin: string | null;
}

/** Identify the requesting client and the destination that will receive authorization. */
export interface ConsentInfo {
  /** Registered client display name. */
  name: string;
  /** Validated redirect URI. */
  callback: string;
}

/** A format's fields as they would be kept: every one with its key. */
export interface ContentFormatCheckOut {
  /** The fields, in the order sent, each with the key code gave it. */
  fields: FormatField[];
}

/** Everything a founder sets on a format: what a save may change, all of it at once. */
export interface ContentFormatDefinition {
  /** What the format is called: "Hero section". */
  name: string;
  /** What the content is and where it appears. Given to the generator and judges as data. */
  description?: string;
  /** The fields a version fills in, in the order shown. */
  fields: FormatField[];
}

/** A format the project saved to use again. */
export interface ContentFormatOut {
  /** The format's id. */
  id: string;
  /** What it is called. */
  name: string;
  /** What content of this format is, in a line. */
  description: string;
  /** Its fields, in order. */
  fields: FormatField[];
  /** When it was last saved. */
  updated_at: string;
}

/** A ready-made format, offered at the start of an improvement. */
export interface ContentFormatTemplateOut {
  /** The template's fixed name. */
  id: string;
  /** What it is called. */
  name: string;
  /** What content of this format is, in a line. */
  description: string;
  /** When to pick it. */
  use: string;
  /** Where its limits come from: the platform, advice, us, or none. */
  limits: LimitSource;
  /** A sentence on its limits. */
  limits_note: string;
  /** Its fields, in order. */
  fields: FormatField[];
}

/** One pack price denominated in USD cents. */
export interface CreditPack {
  /** Catalog key. */
  id: string;
  /** Number of credits in the pack. */
  credits: string;
  /** Total price in USD cents. */
  cents: number;
}

/** One question a scorecard asks of a page, and how much its answer counts. */
export interface Criterion {
  /** The criterion's name within its card: "proof". */
  id: string;
  /** The name of the criterion. */
  title: string;
  /** How much the criterion counts in the card's total, relative to the others. */
  weight: number;
  /** Reference points on the scale, lowest first. */
  anchors: Anchor[];
}

/** One criterion's result across an evaluation's repeats. */
export interface CriterionResultOut {
  /** Agreement across successful gradings of this result. */
  agreement?: Agreement | null;
  /** The criterion's id on the scorecard. */
  criterion_id: string;
  /** The criterion title at the evaluated revision. */
  criterion_title: string;
  /** How much the criterion counts in the total, relative to the others. */
  weight: number;
  /** The mean of the repeats' scores, 0 to 100. */
  score: number;
  /** The lowest score any repeat gave. */
  low: number;
  /** The highest score any repeat gave. */
  high: number;
  /** The one-based PDF page of the capture the judgment rests on. */
  page: number;
  /** What the grader saw there, or the specific thing that is missing. */
  evidence: string;
  /** One change to the page that would raise this score. */
  improvement: string;
}

export type Decision = "approve" | "decline" | "withdraw";

/** Disjoint groups sharing a denominator. Values are percentage points. */
export interface DemographicDistribution {
  /** Demographic measure. */
  metric: DemographicMetric;
  /** Population described by the publisher. */
  population: string;
  /** Geographic scope as published. */
  geography: string;
  /** First year of the reporting period. */
  start_year: number;
  /** Last year when the reporting period spans multiple years. */
  end_year?: number | null;
  /** Published denominator when available. */
  denominator?: number | null;
  /** Whether the population matches the requested audience or is broader. */
  coverage: "target" | "broader";
  /** The shape or interpretation of these data. */
  kind: "bands" | "categories";
  /** Published and modeled groups in this distribution. */
  groups: DemographicGroup[];
  /** Whether all categories and their shares are represented. */
  complete: boolean;
  /** Decimal places in the published shares. */
  precision?: number;
}

/** A published projection of employment change from a specified baseline. */
export interface DemographicForecast {
  /** Published numeric value. */
  value: number;
  /** Bounds supplied by the publisher or derived by the model. */
  interval?: DemographicInterval | null;
  /** Demographic measure. */
  metric: DemographicMetric;
  /** Population described by the publisher. */
  population: string;
  /** Geographic scope as published. */
  geography: string;
  /** First year of the reporting period. */
  start_year: number;
  /** Last year when the reporting period spans multiple years. */
  end_year?: number | null;
  /** Published denominator when available. */
  denominator?: number | null;
  /** Whether the population matches the requested audience or is broader. */
  coverage: "target" | "broader";
  /** The shape or interpretation of these data. */
  kind: "forecast";
  /** Units of the published statistic. */
  unit: "percent_change";
  /** Baseline for the percentage change. */
  base_year: number;
  /** Final year of the projection. */
  horizon_year: number;
  /** Published intermediate projections relative to the same baseline. */
  series?: DemographicPoint[];
}

/** One category or inclusive numeric band, with its share and reporting state. */
export interface DemographicGroup {
  /** Group label as published. */
  label: string;
  /** Share in percentage points, or null when unavailable. */
  value: number | null;
  /** Whether the value was published, modeled, unavailable, or suppressed. */
  state?: "reported" | "missing" | "suppressed" | "modeled";
  /** Inclusive lower bound in years or people. */
  lower_age_or_size?: number | null;
  /** Inclusive upper bound, or null for an open band. */
  upper_age_or_size?: number | null;
  /** Bounds supplied by the publisher or derived by the model. */
  interval?: DemographicInterval | null;
}

/** Published uncertainty or the bounds implied by partial audience data. */
export interface DemographicInterval {
  /** Inclusive lower bound in the same units as the observation. */
  lower: number;
  /** Inclusive upper bound in the same units as the observation. */
  upper: number;
  /** The shape or interpretation of these data. */
  kind: "confidence" | "model_range" | "published_range";
  /** Publisher confidence level as a percentage when applicable. */
  level?: number | null;
}

/** The demographic measures supported by Persona Research. */
export type DemographicMetric = "age" | "sex" | "gender" | "education" | "seniority" | "team_size" | "employer_industry" | "employer_size" | "pay" | "employment_count" | "employment_outlook";

/** The published reference distribution used to allocate unknown shares. */
export interface DemographicModel {
  /** Versioned estimation method. */
  method?: "reference_proportional_v1";
  /** Model assessment of how strongly the evidence supports this statement or estimate. */
  confidence?: ResearchConfidence | null;
  /** Broader published distribution used to model missing shares. */
  reference: DemographicDistribution;
  /** Run-local sources for the reference distribution. */
  reference_source_ids: string[];
}

/** A verified measure, with run-local references to its sources. */
export interface DemographicObservation {
  /** Model assessment of this reference population as a proxy for the target audience. */
  proxy_confidence?: ResearchConfidence | null;
  /** Published or modeled demographic measurement. */
  data: DemographicDistribution | DemographicStatistic | DemographicForecast;
  /** Run-local sources for the audience measurement. */
  source_ids: string[];
  /** Reference and method when values were modeled. */
  model?: DemographicModel | null;
}

/** Employment change for one year, relative to the forecast baseline. */
export interface DemographicPoint {
  /** Published numeric value. */
  value: number;
  /** Bounds supplied by the publisher or derived by the model. */
  interval?: DemographicInterval | null;
  /** Projection year. */
  year: number;
}

/** A published pay or employment statistic. */
export interface DemographicStatistic {
  /** Published numeric value. */
  value: number;
  /** Bounds supplied by the publisher or derived by the model. */
  interval?: DemographicInterval | null;
  /** Demographic measure. */
  metric: DemographicMetric;
  /** Population described by the publisher. */
  population: string;
  /** Geographic scope as published. */
  geography: string;
  /** First year of the reporting period. */
  start_year: number;
  /** Last year when the reporting period spans multiple years. */
  end_year?: number | null;
  /** Published denominator when available. */
  denominator?: number | null;
  /** Whether the population matches the requested audience or is broader. */
  coverage: "target" | "broader";
  /** The shape or interpretation of these data. */
  kind: "statistic";
  /** Units of the published statistic. */
  unit: "currency" | "people";
  /** The summary statistic reported by the source. */
  statistic: "median" | "mean" | "count";
  /** ISO 4217 code for pay data. */
  currency?: string | null;
  /** Time unit used to report the wage. */
  pay_period?: "hour" | "week" | "month" | "year" | null;
}

/** Public evidence in the same shape used by project findings. */
export interface DirectoryDetail {
  /** Address of this listing or link. */
  id: string;
  /** Exact snapshot shown. */
  snapshot_version: string;
  /** Publisher display name. */
  publisher: string;
  /** Editorial or community. */
  origin: Origin;
  /** Generated fictional identity, once ready. */
  character: PersonaCharacter | null;
  /** Persona title. */
  name: string;
  /** Audience segment. */
  segment: string;
  /** Role in a purchase. */
  buying_role: BuyingRole;
  purchase_context?: PurchaseContext;
  /** Publisher-confirmed description. */
  description: string;
  /** Date of original research. */
  researched_at: string | null;
  /** Shareable research, if available. */
  research: ResearchReportOut | null;
}

/** Public listing metadata and snapshot_version for a preview or import. */
export interface DirectoryEntry {
  /** Address of this listing or link. */
  id: string;
  /** Exact snapshot shown. */
  snapshot_version: string;
  /** Publisher display name. */
  publisher: string;
  /** Editorial or community. */
  origin: Origin;
  /** Generated fictional identity, once ready. */
  character: PersonaCharacter | null;
  /** Persona title. */
  name: string;
  /** Audience segment. */
  segment: string;
  /** Role in a purchase. */
  buying_role: BuyingRole;
  purchase_context?: PurchaseContext;
  /** Publisher-confirmed description. */
  description: string;
  /** Date of original research. */
  researched_at: string | null;
}

/** The approved directory and review capability for this account. */
export interface DirectoryPage {
  /** Discoverable listings. */
  entries: DirectoryEntry[];
  /** Whether the user can moderate submissions. */
  reviewer: boolean;
}

/** Reference to an authenticated file-selection page. */
export interface DocumentHandoff {
  /** Document version to check and score. */
  document_id: string;
  /** Signed-in upload page for the person who owns the file. */
  browser_url: string;
}

/** A prepared native document to score. */
export interface DocumentScoringInput {
  /** Native document input. */
  kind: "document";
  /** Prepared document ID. */
  document_id: string;
}

/** Preparation progress safe to return to a member of the project. */
export interface DocumentStatus {
  /** Project-scoped document version. */
  document_id: string;
  /** Original display filename. */
  filename: string;
  /** Preparation status. */
  state: string;
  /** Reason preparation failed. */
  detail: string | null;
  /** Number of printable pages. */
  page_count: number;
  /** The scoring evidence once preparation completes. */
  evidence_id: string | null;
}

/** A proposal of a described card's questions: its job, and the questions once the job is done. */
export interface DraftOut {
  /** The proposal's progress. */
  job: JobOut;
  /** Completed calibrated draft, once available. */
  draft_id: string | null;
  /** The proposed questions, checked by code; null until done. */
  criteria: Criterion[] | null;
}

/** What the founder said about the scorecard in the wizard: everything a proposal is made from. */
export interface DraftRequest {
  /** The wizard's id for this draft. */
  request_id: string;
  /** What the scorecard is called. */
  name: string;
  /** What it should judge, in the founder's words. */
  description: string;
  /** The optional source for the questions. */
  authoring_source: ScorecardAuthoringSource;
  /** Revision being regenerated, if any. */
  base_scorecard_revision_id?: string | null;
}

/**
 * What sort of source a piece of evidence is, which decides how much it can prove.
 *
 * Research sorts a source by its site alone, from a fixed list: a known forum or review site is a practitioner
 * account, and everything else is `other` until something better than a guess can place it.
 */
export type EvidenceKind = "practitioner_account" | "survey" | "official" | "job_post" | "vendor_page" | "user_note" | "other";

/** Only the terminal that opened the browser holds the verifier. */
export interface Exchange {
  /** Single-use browser approval code. */
  code: string;
  /** Private PKCE verifier. */
  verifier: string;
}

/**
 * What one field of a content format holds: the whole vocabulary a founder builds a format from.
 *
 * There is no list kind. Any field may allow more than one answer (store/formats.py, `Repeat`), so "a list of
 * benefits" is a text field that repeats and "pricing plans" is a group that repeats.
 */
export type FieldKind = "text" | "number" | "choice" | "yes_no" | "group";

/** The Firebase web config the browser signs in with. Public by design (config.py). */
export interface FirebaseConfig {
  /** Firebase web API key. */
  api_key: string;
  /** Firebase Auth domain the sign-in pop-up opens on. */
  auth_domain: string;
  /** Firebase project id. */
  project_id: string;
  /** Firebase web app id. */
  app_id: string;
}

/** One field of a format: what it is called, what kind of answer it takes, and that kind's limits. */
export interface FormatField {
  /** The field's name in a version's content. Left empty, code makes it from the label. */
  key?: string;
  /** What the founder calls the field: "Headline". */
  label: string;
  /** What kind of answer it takes. */
  kind: FieldKind;
  /** What should go here, in the founder's words. Given to the generator as data. */
  instructions?: string;
  /** Set when the field takes more than one answer; None for exactly one. */
  repeat?: Repeat | null;
  /** Text only: whether the answer may run to paragraphs, not one line. */
  long?: boolean;
  /** Text only: the fewest characters. */
  min_length?: number | null;
  /** Text only: the most characters. */
  max_length?: number | null;
  /** Text only: a form the words must take, such as a web address. */
  text_format?: TextFormat;
  /** Number only: the smallest allowed. */
  minimum?: number | null;
  /** Number only: the largest allowed. */
  maximum?: number | null;
  /** Number only: whether the answer must be a whole number. */
  whole?: boolean;
  /** Choice only: the answers allowed, in order. */
  choices?: string[];
  /** Group only: the fields that belong together. None of them is itself a group. */
  fields?: FormatField[];
}

export type Grant = "read" | "write" | "run" | "create_projects";

/** Start a You revise improvement from a completed score. */
export interface HumanImprovementRequest {
  /** What to call it: "Make pricing clear to procurement". */
  name: string;
  /** What the change should achieve. */
  goal?: string;
  /** A completed score run with one scorecard: the starting version. */
  starting_version_id: string;
}

/** One scorecard an improvement is judged with. */
export interface ImprovementCardOut {
  /** The scorecard revision graded with. */
  scorecard_revision_id: string;
  /** The scorecard's name when the improvement started. */
  name: string;
}

/** The version the team chose, and why. Recording it completes the improvement. */
export interface ImprovementDecision {
  /** The chosen version: a later score run (You revise) or a written version (AI writes). */
  version_id: string;
  /** What the team decided about the change and why. */
  note: string;
}

/** One improvement with every version, best first. */
export interface ImprovementDetailOut {
  /** Resource identity for app requests. */
  id: string;
  /** Canonical browser URL component. */
  url_segment?: string | null;
  /** The project it belongs to. */
  project_id: string;
  /** Who makes the new versions: the team (`human`) or Persona Score (`ai`). */
  mode: ImprovementMode;
  /** What the team calls it. */
  name: string;
  /** What the change should achieve. */
  goal: string;
  /** The scorecards it is judged with. */
  scorecards: ImprovementCardOut[];
  /** The starting version: a score run (You revise) or the founder's own written version (AI writes). */
  starting_version_id: string | null;
  /** The starting version's score, 0 to 100, once it has one. */
  starting_score: number | null;
  /** The best later version so far; for AI writes, final once the last check completes. */
  best_version_id: string | null;
  /** That version's score, 0 to 100. */
  best_score: number | null;
  /** Agreement across complete checks of the leading written version. */
  best_agreement?: Agreement | null;
  /** How many later versions there are, not counting the starting version. */
  version_count: number;
  /** The team's decision, once recorded. */
  decision: ImprovementDecision | null;
  /** When it was started. */
  created_at: string;
  /** For AI writes: its plan and progress. Null for You revise. */
  ai: AiProgressOut | null;
  /** For AI writes, the fields to lay each version's content out by. */
  fields: FormatField[];
  /** The starting version and every later one: scored versions best first, then those not yet judged. */
  versions: VersionOut[];
  /** How the best stands against the starting version. For AI writes, only after the final check. */
  outcome: "better" | "within_noise" | "not_better" | null;
}

/** Who makes an improvement's new versions (docs/design/improve.md). */
export type ImprovementMode = "human" | "ai";

/** An improvement of either kind, as the Improve list shows it. */
export interface ImprovementOut {
  /** Resource identity for app requests. */
  id: string;
  /** Canonical browser URL component. */
  url_segment?: string | null;
  /** The project it belongs to. */
  project_id: string;
  /** Who makes the new versions: the team (`human`) or Persona Score (`ai`). */
  mode: ImprovementMode;
  /** What the team calls it. */
  name: string;
  /** What the change should achieve. */
  goal: string;
  /** The scorecards it is judged with. */
  scorecards: ImprovementCardOut[];
  /** The starting version: a score run (You revise) or the founder's own written version (AI writes). */
  starting_version_id: string | null;
  /** The starting version's score, 0 to 100, once it has one. */
  starting_score: number | null;
  /** The best later version so far; for AI writes, final once the last check completes. */
  best_version_id: string | null;
  /** That version's score, 0 to 100. */
  best_score: number | null;
  /** Agreement across complete checks of the leading written version. */
  best_agreement?: Agreement | null;
  /** How many later versions there are, not counting the starting version. */
  version_count: number;
  /** The team's decision, once recorded. */
  decision: ImprovementDecision | null;
  /** When it was started. */
  created_at: string;
  /** For AI writes: its plan and progress. Null for You revise. */
  ai: AiProgressOut | null;
}

/** How much work an AI writes improvement does: how many rounds, and how many new versions in each. */
export type ImprovementSize = "quick" | "standard" | "thorough";

/** The mailbox to which the invitation is bound. */
export interface InviteAddress {
  /** Recipient email address. */
  email: string;
}

/** One-time delivery to the issuing owner. */
export interface IssuedKey {
  /** Inventory record. */
  key: KeyInfo;
  /** Bearer credential. Save in a secret manager now. */
  secret: string;
}

/** How far a piece of long-running work has got. */
export interface JobOut {
  /** The job's id. */
  id: string;
  /** Where it stands. `done` and `failed` are final. */
  state: JobState;
  /** What it is doing now, in words to show: "Capturing the page". Empty when idle. */
  stage: string;
  /** How many of its steps have finished. */
  done: number;
  /** How many steps it has in all. */
  total: number;
  /** Why it failed, in plain language; null unless it did. */
  error: string | null;
  /** The estimated price of the model calls it has made so far. */
  cost_usd: number;
  /** When work began (UTC); null while queued. */
  started_at: string | null;
  /** When it ended, done or failed (UTC). */
  finished_at: string | null;
}

/** Where a piece of long-running work stands. `done` and `failed` are final. */
export type JobState = "queued" | "running" | "done" | "failed";

/** Workspace named on the review screen and destination after joining. */
export interface JoinWorkspace {
  /** Workspace display name. */
  name: string;
  /** Workspace ID. */
  workspace_id: string;
}

export type JsonValue = unknown;

/** Execution parameters pinned together when a Judge is quoted. */
export interface JudgeConfiguration {
  /** Ordered grading model entries. */
  models: JudgeModel[];
  /** Maximum rubric criteria in each grading request. */
  criteria_per_call: number;
}

/** A named workspace configuration and its expected edit revision. */
export interface JudgeEdit {
  /** Workspace display name. */
  name: string;
  /** Ordered grading slots and criteria per request. */
  config: JudgeConfiguration;
  /** Revision required for an edit. */
  revision?: number;
  /** Whether the Judge was removed from selection. */
  archived?: boolean;
}

/** What an unsaved configuration would cost, whole and by model entry. */
export interface JudgeEstimate {
  /** Price per completed card for the whole Judge. */
  credits_per_scorecard: string;
  /** Price of each model entry on its own, in the configuration's order. Rounding can differ from the whole. */
  models: string[];
}

/** The selectable Judges and measured model capabilities in this workspace. */
export interface JudgeLibrary {
  /** Selectable configurations in the workspace. */
  judges: JudgeView[];
  /** Selectable reasoning levels by supported model. */
  models: Record<string, string[]>;
  /** Effective price book version. */
  version: string;
  /** Whether this member can manage Judges. */
  owner: boolean;
}

/** One model's contribution to the final mean. */
export interface JudgeModel {
  /** Provider model identifier. */
  model: string;
  /** Effective reasoning level for this model. */
  effort: ModelEffort;
  /** Required complete samples from this model. */
  repeats: number;
}

/** A library entry with its published cost per completed card. */
export interface JudgeView {
  /** Workspace display name. */
  name: string;
  /** Ordered grading slots and criteria per request. */
  config: JudgeConfiguration;
  /** Revision required for an edit. */
  revision?: number;
  /** Whether the Judge was removed from selection. */
  archived?: boolean;
  /** Stable identifier accepted by scoring requests. */
  id: string;
  /** Published price per completed card, when available. */
  credits_per_scorecard: string | null;
}

/** A conventional API key keeps the public REST operations and defaults to read permission. */
export interface KeyCreate {
  /** Integration name shown to workspace owners. */
  name: string;
  /** The single project this credential can reach. */
  project_id?: string | null;
  /** Explicitly allow access across this workspace. */
  workspace_wide?: boolean;
  /** Allowed API operations. */
  grants?: Grant[];
  /** Lifetime in days from issuance. */
  expires_in_days?: number;
}

/** Inventory and lifecycle audit record, safe to display after issuance. */
export interface KeyInfo {
  /** Public credential identifier. */
  id: string;
  /** Owning workspace. */
  workspace_id: string;
  /** Restricted project, or null for workspace reach. */
  project_id: string | null;
  /** Integration name. */
  name: string;
  /** Operations the owner granted. */
  grants: AgentGrant[];
  /** Account that issued the key. */
  created_by: string;
  /** Time of issuance. */
  created_at?: string;
  /** Time access ends. */
  expires_at: string;
  /** Last successful authentication. */
  last_used_at?: string | null;
  /** Time of revocation. */
  revoked_at?: string | null;
  /** Account that revoked access. */
  revoked_by?: string | null;
  /** Credential replaced during rotation. */
  replaces?: string | null;
  /** Connection that authorized this delegated credential. */
  parent_connection_id?: string | null;
}

/** A card's most recent standalone score, from whichever of its revisions graded it. */
export interface LastScoreOut {
  /** The run that produced it, to open its result. */
  run_id: string;
  /** The mean score across valid repeats. */
  score: number;
  /** The lowest valid repeat. */
  low: number | null;
  /** The highest valid repeat. */
  high: number | null;
  /** Agreement across successful gradings of this result. */
  agreement?: Agreement | null;
  /** Evaluated URL or document filename. */
  source_label?: string | null;
  /** The evaluated scorecard revision. */
  revision_number?: number | null;
  /** When that run was asked for (UTC). */
  scored_at: string;
}

/** Where a ready-made format's limits come from. */
export type LimitSource = "platform" | "recommended" | "suggested" | "none";

/** Local sign-in request. */
export interface Login {
  /** Operator-provisioned email address. */
  email: string;
  /** Account password. */
  password: string;
}

/** GET /api/me: the signed-in user and the workspaces they can work in. */
export interface MeOut {
  /** The user's id. */
  user_id: string;
  /** The account's email address, when it has one. */
  email: string | null;
  /** The account's display name, when it has one. */
  name: string | null;
  /** The user's workspaces, personal one first. Never empty. */
  workspaces: WorkspaceOut[];
}

/** What a member may do in a workspace. */
export type MemberRole = "owner" | "member";

export type ModelEffort = "low" | "medium" | "high" | "xhigh" | "max";

/** Immutable native version and its human-readable name. */
export interface NativeSource {
  /** Source kind. */
  kind: "document";
  /** Original upload version used to produce the evidence. */
  document_id: string;
  /** User-supplied native filename. */
  filename: string;
}

/** The body of POST /api/projects/{project_id}/personas/wizard: what the creation wizard collects. */
export interface NewPersona {
  /** What the persona is called, usually a role: "Head of Product". */
  name: string;
  /** Where they work: "20 to 80 person B2B software companies". Optional. */
  segment?: string;
  /** Who they are, what they are trying to do and what worries them. Optional. */
  description?: string;
  purchase_context?: PurchaseContext;
  /** The part they play when the product is bought. */
  buying_role?: BuyingRole;
  /** Default authoring weight when added to a committee, from 0 to 4. */
  default_committee_weight?: number;
  /** Made by the wizard when it opens and kept across retries; fixes the new persona's id. */
  request_id: string;
  /** The parts of the persona to research: the role and at least one more. */
  research_modules: ResearchModule[];
  /** The research price the user accepted, priced with this request id. Without one the wizard is refused (409) and nothing is written. */
  quote_id?: string | null;
}

export type Origin = "editorial" | "community";

/** Checkout selection; clients cannot set the monetary amount or credits. */
export interface PackRequest {
  /** Pack id in the current catalog. */
  pack: string;
  /** Client purchase attempt, reused when retrying checkout. */
  request_id?: string;
}

/** A fictional visual identity generated from a persona's professional context. */
export interface PersonaCharacter {
  /** The character's invented first name. */
  first_name: string;
  /** A resized WebP portrait embedded in the snapshot so shared profiles survive deletion. */
  portrait: string;
  /** A close crop of the head for small chips. Absent on a portrait that frames only the head. */
  face?: string | null;
}

/** Persona identity in permanent project assignment order. */
export type PersonaColor = "coral" | "teal" | "butter" | "lilac";

/** The body of POST /api/projects/{project_id}/personas: what the add-persona form collects. */
export interface PersonaCreate {
  /** What the persona is called, usually a role: "Head of Product". */
  name: string;
  /** Where they work: "20 to 80 person B2B software companies". Optional. */
  segment?: string;
  /** Who they are, what they are trying to do and what worries them. Optional. */
  description?: string;
  purchase_context?: PurchaseContext;
  /** The part they play when the product is bought. */
  buying_role?: BuyingRole;
  /** Default authoring weight when added to a committee, from 0 to 4. */
  default_committee_weight?: number;
}

/** One persona with its current research. */
export interface PersonaDetailOut {
  /** The persona's id. */
  id: string;
  /** Canonical browser URL component. */
  url_segment?: string | null;
  /** The project it belongs to. */
  project_id: string;
  /** What the persona is called, usually a role: "Head of Product". */
  name: string;
  /** Where they work. Empty when not given. */
  segment: string;
  /** Who they are and what they care about. Empty when not given. */
  description: string;
  /** Generated fictional identity, once ready. */
  character: PersonaCharacter | null;
  /** Permanent project color of this persona. */
  persona_color: PersonaColor;
  /** Whether the persona is a favorite in its project. */
  favorited: boolean;
  purchase_context?: PurchaseContext;
  /** The part they play when the product is bought. */
  buying_role: BuyingRole;
  /** Default authoring weight when added to a committee, from 0 to 4. */
  default_committee_weight: number;
  /** The parts its research covers: the role and at least one more. */
  research_modules: ResearchModule[];
  /** When it was added (UTC). */
  created_at: string;
  /** The directory listing it was copied from; null if it was not copied from one. */
  copied_from_listing_id: string | null;
  /** Latest character generation job. */
  character_job: JobOut | null;
  /** When its current research was written (UTC); null if it has never been researched. */
  researched_at: string | null;
  /** Its newest research run, whatever its state: how far it has got, or why it failed. Null if none. */
  research_job: JobOut | null;
  /** Its current research; null if it has none yet. */
  research: ResearchReportOut | null;
}

/** The desired favorite status for a project persona. */
export interface PersonaFavorite {
  /** Whether to favorite this persona in its project. */
  favorited: boolean;
}

/** One persona. */
export interface PersonaOut {
  /** The persona's id. */
  id: string;
  /** Canonical browser URL component. */
  url_segment?: string | null;
  /** The project it belongs to. */
  project_id: string;
  /** What the persona is called, usually a role: "Head of Product". */
  name: string;
  /** Where they work. Empty when not given. */
  segment: string;
  /** Who they are and what they care about. Empty when not given. */
  description: string;
  /** Generated fictional identity, once ready. */
  character: PersonaCharacter | null;
  /** Permanent project color of this persona. */
  persona_color: PersonaColor;
  /** Whether the persona is a favorite in its project. */
  favorited: boolean;
  purchase_context?: PurchaseContext;
  /** The part they play when the product is bought. */
  buying_role: BuyingRole;
  /** Default authoring weight when added to a committee, from 0 to 4. */
  default_committee_weight: number;
  /** The parts its research covers: the role and at least one more. */
  research_modules: ResearchModule[];
  /** When it was added (UTC). */
  created_at: string;
  /** The directory listing it was copied from; null if it was not copied from one. */
  copied_from_listing_id: string | null;
  /** Latest character generation job. */
  character_job: JobOut | null;
  /** When its current research was written (UTC); null if it has never been researched. */
  researched_at: string | null;
  /** Its newest research run, whatever its state: how far it has got, or why it failed. Null if none. */
  research_job: JobOut | null;
}

export type PersonaReference = ProjectPersonaRef | SharedPersonaRef;

/** An existing persona, or the authoring request for a persona being created. */
export interface PersonaResearchPricingTarget {
  /** Persona research pricing target. */
  kind: "persona_research";
  /** Existing persona to research. */
  persona_id?: string | null;
  /** Authoring request for a new persona. */
  authoring_request_id?: string | null;
}

/** One persona the model proposed. It is not a persona until it is added. */
export interface PersonaSuggestionOut {
  /** Its place in the suggestions, `suggestion_1` on. */
  id: string;
  /** A role. */
  name: string;
  /** Where they work. */
  segment: string;
  /** What they are responsible for, want and worry about. */
  description: string;
  /** The part they play when the product is bought. */
  buying_role: BuyingRole;
  /** How much their opinion decides a purchase, 0 to 4. */
  weight: number;
  /** Why this person matters for this product. */
  reason: string;
}

/** The newest personas suggested for the project, and the newest suggestion run. */
export interface PersonaSuggestionSetOut {
  /** Newest completed suggestion set ID. */
  id: string | null;
  /** The newest suggestion run; null if none was started. */
  job: JobOut | null;
  /** When the suggestions were written; null if none yet. */
  created_at: string | null;
  /** The newest finished run's suggestions, without any the project has since added. */
  suggestions: PersonaSuggestionOut[];
}

/** Portable persona with the same id field used by CLI list and show commands. */
export interface PortablePersona {
  /** Project persona identifier. */
  id: string;
  /** When the document was first written (UTC). */
  created_at?: string;
  /** The workspace the document belongs to. */
  workspace_id: string;
  /** The project the document belongs to. */
  project_id: string;
  /** What the persona is called, usually a role: "Head of Product". */
  name: string;
  /** Where they work: "20 to 80 person B2B software companies". */
  segment?: string;
  /** Who they are and what they care about, in the user's words. Put in front of the grader. */
  description?: string;
  purchase_context?: PurchaseContext;
  /** The part they play when the product is bought. */
  buying_role?: BuyingRole;
  /** Default authoring weight when added to a committee, from 0 to 4. */
  default_committee_weight?: number;
  /** Generated fictional identity, once ready. */
  character?: PersonaCharacter | null;
  /** Permanent project color of this persona. */
  persona_color?: PersonaColor;
  /** Whether the persona is a favorite in its project. */
  favorited?: boolean;
  /** The directory snapshot this persona came from. */
  source_snapshot_version?: string | null;
  /** The approved directory listing it was copied from. Never an unlisted link's key, which is a capability; null for a persona made in the project or copied from a link. */
  copied_from_listing_id?: string | null;
  /** The parts of the persona its research covers: the role and at least one more. */
  research_modules?: ResearchModule[];
  /** The ID of the user who added it. */
  created_by: string;
}

/** Saved research with a terminal-facing identifier. */
export interface PortableResearch {
  /** Project research identifier. */
  id: string;
  /** When the document was first written (UTC). */
  created_at?: string;
  /** The workspace the document belongs to. */
  workspace_id: string;
  /** The project the document belongs to. */
  project_id: string;
  /** The persona it is about. */
  persona_id: string;
  /** Source snapshot version for imported research. */
  source_snapshot_version?: string | null;
  /** The job that produced it, which carries its cost. */
  job_id?: string | null;
  /** Whether this research ran directly in a local terminal. */
  foreground?: boolean;
  /** The model that searched, read and wrote it. */
  model: string;
  /** What this person is responsible for, in a few sentences. */
  role_summary?: string;
  /** Model assessment of the evidence supporting the role summary. */
  role_confidence?: ResearchConfidence | null;
  /** The sources the provider tied to the role summary, set by code. */
  role_source_ids?: string[];
  /** The claims found for the researched_modules asked for, hypotheses included. */
  claims: Claim[];
  /** Structured demographic observations. Null on legacy research. */
  demographics?: DemographicObservation[] | null;
  /** Structured psychographic figures. Null when the section was not researched. */
  psychographics?: PsychographicObservation[] | null;
  /** Every page the provider cited, each once. */
  sources?: Source[];
  /** The web searches the provider ran, as it reported them. */
  searches?: string[];
  /** The modules this run covered. An omitted module was outside the research scope. */
  researched_modules?: ResearchModule[];
  /** The ID of the user who asked for it. */
  created_by: string;
}

/** Immutable scorecard revision with its terminal-facing identifier. */
export interface PortableScorecard {
  /** What the card is called in the library: "Pricing page for buyers". */
  name: string;
  /** What the card judges, in the founder's words. Shown to the grader as data. */
  description?: string | null;
  /** The card's authoring source. */
  authoring_source?: ScorecardAuthoringSource;
  /** Shared authoring provenance. */
  shared_versions?: SharedPersonaVersion[];
  /** The fixed template the card started from, if any. Its visit is told to the grader. */
  template?: CardTemplate | null;
  /** The questions asked, in the order they are shown. */
  criteria: Criterion[];
  /** Hidden from the library and from scoring; its history stays. */
  archived?: boolean;
  /** Private provenance for this rubric. */
  calibration?: CalibrationRecord | null;
  /** Project scorecard revision identifier. */
  id: string;
  /** When the document was first written (UTC). */
  created_at?: string;
  /** The workspace the document belongs to. */
  workspace_id: string;
  /** The project the document belongs to. */
  project_id: string;
  /** Shared by every revision of this scorecard. */
  scorecard_id: string;
  /** Revision number within the scorecard. */
  revision_number?: number;
  /** How the card's first revision was made. */
  origin: CardOrigin;
}

/** How a reading of the product's website proposed to describe the product. Nothing in it is saved yet. */
export interface ProductAnalysisOut {
  /** The reading's id. */
  id: string;
  /** When the reading finished (UTC). */
  created_at: string;
  /** The website that was read. */
  url: string;
  /** What the product is, who it is for and what it does for them. */
  description: string;
  /** The kind of product in a few words. */
  category: string;
  /** The named products a buyer would compare it with. */
  alternatives: string[];
}

/** The product definition shared by project creation, product editing and portable files. */
export interface ProductDefinition {
  /** The kind of product in a few words: "product analytics". */
  category?: string;
  /** Up to five named products a buyer would compare it with. */
  alternatives?: string[];
  /** The product's website. Optional; http or https only. */
  url?: string | null;
  /** What the product is, who it is for and what it does for them. */
  description?: string;
}

/** What a project's product is, as the user described it. */
export interface ProductOut {
  /** The product's website, if the user gave one. */
  url: string | null;
  /** A short description of the product in the user's words. */
  description: string;
  /** The kind of product in a few words. */
  category: string;
  /** The named products a buyer would compare it with. */
  alternatives: string[];
}

/** The project's product description, and the newest reading of its website if one was asked for. */
export interface ProductSetupOut {
  /** The description as saved. */
  product: ProductOut;
  /** What the newest finished reading proposed; null if the site was never read. */
  analysis: ProductAnalysisOut | null;
  /** The newest reading's job; null if none was started. */
  analysis_job: JobOut | null;
}

/** Replace the saved product with this definition. */
export interface ProductUpdate {
  /** Complete replacement of the saved product. */
  product: ProductDefinition;
}

/** Resolved components of a project URL. */
export interface ProjectAddress {
  /** The project component. */
  project: AddressIdentity;
  /** Resource components resolved within this project. */
  resources: Record<string, AddressIdentity>;
}

/** The name and optional product definition for a new project. */
export interface ProjectCreate {
  /** The project's name, e.g. "Acme onboarding". */
  name: string;
  /** The product the project studies. */
  product?: ProductDefinition;
}

/** A project in the signed-in application. */
export interface ProjectOut {
  /** The project's id. */
  id: string;
  /** Canonical browser URL component. */
  url_segment?: string | null;
  /** The project's name. */
  name: string;
  /** The product the project studies. */
  product: ProductOut;
  /** The ID of the user who made it. */
  created_by: string;
  /** When it was made (UTC). */
  created_at: string;
  /** The workspace it belongs to. */
  workspace_id: string;
}

/** A persona that must belong to the consuming project. */
export interface ProjectPersonaRef {
  /** A project-owned persona reference. */
  kind: "project";
  /** The project's persona id. */
  persona_id: string;
}

/** The kinds of psychographic measure Persona Research records. */
export type PsychographicDimension = "work_style" | "work_value" | "interest" | "attitude" | "priority";

/** One published psychographic figure and the population it describes, independent of citation ids. */
export interface PsychographicMeasure {
  /** What kind of trait the figure measures. */
  dimension: PsychographicDimension;
  /** The trait, value, interest or statement, worded as published. */
  trait: string;
  /** A rating on the publisher's scale, or the share of the population in percentage points. */
  kind: "rating" | "share";
  /** The published rating or share. */
  value: number;
  /** The publisher's scale, for a rating only. */
  scale?: PsychographicScale | null;
  /** Population described by the publisher. */
  population: string;
  /** Geographic scope as published. */
  geography: string;
  /** The year the figure was published or collected, when the source states it. */
  year?: number | null;
  /** Published sample size. */
  denominator?: number | null;
  /** Whether the population matches the requested audience or is broader. */
  coverage: "target" | "broader";
}

/** A verified measure, with run-local references to its sources. */
export interface PsychographicObservation {
  /** Published psychographic measurement. */
  data: PsychographicMeasure;
  /** Run-local sources for the measurement. */
  source_ids: string[];
}

/** The ends of the publisher's rating scale, such as 1 to 5 or 0 to 100. */
export interface PsychographicScale {
  /** The lowest rating the publisher's scale allows. */
  low: number;
  /** The highest rating the publisher's scale allows. */
  high: number;
}

/** Whether the buyer acts for an organization or for personal or household needs. */
export type PurchaseContext = "professional" | "consumer";

/** The maximum and shortfall to display before submission. */
export interface QuoteOut {
  /** Single-use quote id. */
  id: string;
  /** Maximum charge in credits. */
  maximum_credits: string;
  /** Workspace credit policy. */
  billing_mode?: string;
  /** Grading model or panel pinned for this quote. */
  model?: string | null;
  /** Minimum requested samples per selected card. */
  repeats?: number | null;
  /** Standard total for these cards, or null for research. */
  standard_credits: string | null;
  /** Premium total for these cards, or null for research. */
  premium_credits: string | null;
  /** Additional credits needed. */
  shortfall_credits: string;
  /** Workspace that owns the balance. */
  workspace_id: string;
}

/** Selected pricing target and scoring options. Prices always come from the server. */
export interface QuoteRequest {
  /** The work these credit terms will price. */
  pricing_target: ScoreRunPricingTarget | PersonaResearchPricingTarget;
  /** Saved workspace Judge. Omit for the default. */
  judge_id?: string | null;
  /** Current scorecard revisions to price for scoring. */
  scorecard_revision_ids?: string[];
}

/** A rotating credential from the operating system's credential store. */
export interface Refresh {
  /** Current refresh token. */
  refresh_token: string;
}

/** How many answers a repeating field takes: a list of benefits, or of pricing plans. */
export interface Repeat {
  /** The fewest answers a version may give. */
  at_least?: number;
  /** The most answers a version may give. */
  at_most?: number;
}

/** How strongly the model thinks the cited evidence supports this statement. */
export interface ResearchConfidence {
  /** Five ordered levels from very low to very high. */
  level: 1 | 2 | 3 | 4 | 5;
  /** Short evidence-based explanation for this assessment. */
  reason: string;
}

/** A part of a persona its research covers. The user chooses them; the role is always one (sections.py). */
export type ResearchModule = "role" | "pains" | "triggers" | "objections" | "demographics" | "psychographics" | "tools" | "buying";

/** What one research run found about a persona. */
export interface ResearchReportOut {
  /** The research's id. */
  id: string;
  /** When it was written (UTC). */
  created_at: string;
  /** The model that searched, read and wrote it. */
  model: string;
  /** What this person is responsible for, in a few sentences. */
  role_summary: string;
  /** Model assessment of the evidence supporting the role summary. */
  role_confidence?: ResearchConfidence | null;
  /** The sources the provider tied to the role summary. */
  role_source_ids: string[];
  /** The research_modules the run was asked for. A section not listed was not researched, not found empty. */
  researched_modules: ResearchModule[];
  /** The claims of the research_modules asked for, hypotheses included. */
  claims: ClaimOut[];
  /** Structured observations, null on legacy research. */
  demographics?: DemographicObservation[] | null;
  /** Published trait ratings and survey shares; null when the section was not researched. */
  psychographics?: PsychographicObservation[] | null;
  /** Every page cited, each once. */
  sources: SourceOut[];
  /** The web searches the provider ran. */
  searches: string[];
}

/** A new selection of modules to save when starting persona research. */
export interface ResearchSettings {
  /** The modules to research: the role and at least one more. */
  research_modules: ResearchModule[];
}

/** One actionable snapshot_version in the reviewer's queue. */
export interface ReviewItem {
  /** Address of this listing or link. */
  id: string;
  /** Exact snapshot shown. */
  snapshot_version: string;
  /** Publisher display name. */
  publisher: string;
  /** Editorial or community. */
  origin: Origin;
  /** Generated fictional identity, once ready. */
  character: PersonaCharacter | null;
  /** Persona title. */
  name: string;
  /** Audience segment. */
  segment: string;
  /** Role in a purchase. */
  buying_role: BuyingRole;
  purchase_context?: PurchaseContext;
  /** Publisher-confirmed description. */
  description: string;
  /** Date of original research. */
  researched_at: string | null;
  /** Shareable research, if available. */
  research: ResearchReportOut | null;
  /** Which channel is under review. */
  status: "pending" | "published";
}

/** Review a specific snapshot_version. A decline has a reason for the submitter. */
export interface ReviewRequest {
  /** Review action. */
  decision: Decision;
  /** Version reviewed. */
  snapshot_version: string;
  /** Feedback for the submitting team. */
  reason?: string;
}

/** Role to assign to a current member. */
export interface RoleChange {
  /** New workspace role. */
  role: MemberRole;
}

/** Identity displayed on the team roster. */
export interface RosterEntry {
  /** New workspace role. */
  role: MemberRole;
  /** Member's user ID. */
  user_id: string;
  /** Display name, email, or user ID. */
  label: string;
  /** Last known account email. */
  email: string | null;
}

/** A pinned scorecard revision and its evaluation summary, including pending results. */
export interface RunCardOut {
  /** The immutable scorecard revision. */
  scorecard_revision_id: string;
  /** The scorecard identity shared by every revision. */
  scorecard_id: string;
  /** The scorecard name at that revision. */
  name: string;
  /** The revision number of the scorecard. */
  revision_number: number;
  /** The evaluation id, once graded. */
  evaluation_id: string | null;
  /** The mean score across valid repeats. */
  score: number | null;
  /** The lowest score across valid repeats. */
  low: number | null;
  /** The highest score across valid repeats. */
  high: number | null;
  /** Why the evaluation failed to produce a score. */
  error: string | null;
  /** Agreement across successful gradings of this result. */
  agreement?: Agreement | null;
  /** The browser address of the pinned revision. */
  url_segment: string | null;
}

/** The run, its shared capture and the detailed evaluations made so far. */
export interface ScoreRunDetailOut {
  /** The run's id. */
  id: string;
  /** Canonical browser URL component. */
  url_segment?: string | null;
  /** The project it belongs to. */
  project_id: string;
  /** The exact web page or native document scored. */
  scoring_input: NativeSource | WebSource;
  /** Whether a first-page preview is available. */
  has_cover?: boolean;
  /** Quoted Judge name. */
  judge_name?: string | null;
  /** Pinned Judge settings. */
  judge?: JudgeConfiguration | null;
  /** Judge selected for this run. */
  judge_id: string;
  /** The pinned passing mark for this run. */
  passing_score?: 50 | 60;
  /** When the run was requested (UTC). */
  created_at: string;
  /** The run's progress. */
  job: JobOut;
  /** Exact scorecard revisions in selection order. */
  scorecard_revision_ids: string[];
  /** The independent evaluation summaries in selection order. */
  evaluation_summaries: RunCardOut[];
  /** Scoring evidence, once prepared. */
  evidence: ScoringEvidenceOut | null;
  /** The evaluations in card selection order. */
  evaluations: ScorecardEvaluationOut[];
}

/** One capture request with the selected scorecards and their results so far. */
export interface ScoreRunOut {
  /** The run's id. */
  id: string;
  /** Canonical browser URL component. */
  url_segment?: string | null;
  /** The project it belongs to. */
  project_id: string;
  /** The exact web page or native document scored. */
  scoring_input: NativeSource | WebSource;
  /** Whether a first-page preview is available. */
  has_cover?: boolean;
  /** Quoted Judge name. */
  judge_name?: string | null;
  /** Pinned Judge settings. */
  judge?: JudgeConfiguration | null;
  /** Judge selected for this run. */
  judge_id: string;
  /** The pinned passing mark for this run. */
  passing_score?: 50 | 60;
  /** When the run was requested (UTC). */
  created_at: string;
  /** The run's progress. */
  job: JobOut;
  /** Exact scorecard revisions in selection order. */
  scorecard_revision_ids: string[];
  /** The independent evaluation summaries in selection order. */
  evaluation_summaries: RunCardOut[];
}

/** The input that will be evaluated in a score run. */
export interface ScoreRunPricingTarget {
  /** Score run pricing target. */
  kind: "score_run";
  /** Web page or document to score. */
  scoring_input?: ScoringInput;
}

/** Optional persona or committee inputs used when authoring the scorecard. */
export interface ScorecardAuthoringSource {
  /** How this card was informed. */
  kind?: ScorecardSourceKind;
  /** Legacy project persona ids. */
  persona_ids?: string[];
  /** The selected source personas. */
  persona_refs?: PersonaReference[];
  /** The source committee, when selected. */
  committee_id?: string | null;
}

/** The independent result of applying an immutable scorecard to one capture. */
export interface ScorecardEvaluationOut {
  /** The evaluation's id. */
  id: string;
  /** The exact scorecard revision used. */
  scorecard_revision_id: string;
  /** Agreement across successful gradings of this result. */
  agreement?: Agreement | null;
  /** The grading model used for comparison. */
  model: string;
  /** The mean of the repeats' weighted totals; null if grading failed. */
  score: number | null;
  /** The lowest repeat's total. */
  low: number | null;
  /** The highest repeat's total. */
  high: number | null;
  /** Weighted score of each complete sample, in execution order. */
  sample_scores: number[];
  /** How many usable samples the result rests on. */
  repeats: number;
  /** Each criterion's result, in the card's order. */
  criterion_results: CriterionResultOut[];
  /** Why there is no score; null when there is one. */
  error: string | null;
}

/** The app uses the internal identity of each selected revision. */
export interface ScorecardRunCreate {
  /** Saved workspace Judge. Omit for the default. */
  judge_id?: string | null;
  /** Quoted work to reserve. */
  quote_id?: string | null;
  /** Web page or prepared document. */
  scoring_input?: ScoringInput;
  /** Stable comparison label for revisions. */
  comparison_label?: string | null;
  /** Current scorecard revision ids in selection order. */
  scorecard_revision_ids: string[];
}

/** Where the scorecard's author drew its criteria from. */
export type ScorecardSourceKind = "personas" | "none" | "committee";

/** Retained scoring evidence, with browser metadata only for web captures. */
export interface ScoringEvidenceOut {
  /** Identifier for the scoring evidence. */
  id: string;
  /** Prepared document ID for native evidence. */
  document_id: string | null;
  /** Browser metadata for web evidence. */
  web_capture: WebCaptureOut | null;
  /** How evidence preparation ended. */
  outcome: CaptureOutcome;
  /** Preparation failure reason, when available. */
  detail: string | null;
  /** Number of pages in the evidence PDF. */
  page_count: number;
  /** SHA-256 of the evidence PDF, when available. */
  pdf_sha256: string | null;
  /** Evidence creation time in UTC. */
  created_at: string;
}

export type ScoringInput = WebScoringInput | DocumentScoringInput;

/** Public metadata for a terminal authorized by the account holder. */
export interface SessionInfo {
  /** Identifier for revoking this terminal. */
  id: string;
  /** When the browser approved access. */
  created_at: string;
  /** Absolute session expiry. */
  expires_at: string;
}

/** Confirmation of the publisher and the exact preview the user saw. */
export interface ShareRequest {
  /** Publisher display name. */
  publisher: string;
  /** Preview snapshot_version confirmed. */
  snapshot_version: string;
}

/** A stable approved directory listing, independent of the consuming project. */
export interface SharedPersonaRef {
  /** An approved shared persona reference. */
  kind: "shared";
  /** The public listing id, never a private share token. */
  listing_id: string;
}

/** Provenance for an approved shared profile used to author a revision. */
export interface SharedPersonaVersion {
  /** The originating approved listing. */
  listing_id: string;
  /** The exact published version used. */
  snapshot_version: string;
  /** The published role title at that version. */
  name: string;
}

/** The source team's private view of publication status. */
export interface SharingState {
  /** Current shareable fields. */
  preview: DirectoryDetail;
  /** Active unlisted link. */
  share_token: string | null;
  /** Approved listing id. */
  listing_id: string | null;
  /** Frozen submission awaiting review, visible only to the source team. */
  pending: DirectoryDetail | null;
  /** Reviewer feedback. */
  reason: string;
}

/** One page the model provider cited. */
export interface Source {
  /** The source's id within its research. */
  id: string;
  /** The page's own address. None when the provider gave only a link of its own that led nowhere. */
  url?: string | null;
  /** The site it is on, "reddit.com". Empty when not known. */
  domain?: string;
  /** The page's title as the provider gave it. Empty when it gave none. */
  title?: string;
  /** What sort of source it is, by its site. */
  kind?: EvidenceKind;
  /** Passages of the page the provider returned with the citation. Empty when it returned none. */
  excerpts?: string[];
}

/** One page research cites. */
export interface SourceOut {
  /** The source's id within its research. */
  id: string;
  /** The page's address; null when only its site is known. */
  url: string | null;
  /** The site it is on, "reddit.com". Empty when not known. */
  domain: string;
  /** The page's title. Empty when the provider gave none. */
  title: string;
  /** What sort of source it is, by its site. */
  kind: EvidenceKind;
}

/** A persona associated with the card's source. */
export interface SourcePersonaOut {
  /** The project persona id, when local. */
  persona_id: string | null;
  /** The authoring persona reference. */
  persona_ref: PersonaReference | null;
  /** The persona's name. */
  name: string;
  /** Permanent identity color of a project persona. */
  color: PersonaColor | null;
  /** Persona identity when its portrait is ready. */
  character: PersonaCharacter | null;
}

/** Invitation details reserved for owners. */
export interface TeamInvitation {
  /** Invited mailbox. */
  email: string;
  /** Secret used by the copy invitation link action. */
  token: string;
  /** AgentMail submission status. */
  delivery: "pending" | "sent" | "failed";
}

/** Roster and viewer permissions, with invitation details only for owners. */
export interface TeamView {
  /** Workspace display name. */
  name: string;
  /** Current user's UID. */
  user_id: string;
  /** Whether this viewer can manage the team. */
  owner: boolean;
  /** Workspace members. */
  members: RosterEntry[];
  /** Pending invitations visible to this viewer. */
  invitations: TeamInvitation[];
}

/** A fixed template a card can start from. */
export interface TemplateOut {
  /** The template's name. */
  template: CardTemplate;
  /** What the template is called. */
  name: string;
  /** The visit the grader imagines with this template. */
  visit: string;
  /** The template's questions, weights and anchors. */
  criteria: Criterion[];
}

/** A particular form a text field's words must take, checked by code. */
export type TextFormat = "plain" | "url" | "email";

/** Secrets disclosed only on successful code or refresh exchange. */
export interface TokenPair {
  /** Short-lived first-party API bearer. */
  access_token: string;
  /** Single-use refresh credential. */
  refresh_token: string;
  /** Seconds until the access token expires. */
  expires_in?: number;
}

/** Where a file-capable client may transfer this one document. */
export interface UploadSession {
  /** Immutable document version. */
  document_id: string;
  /** Private resumable transfer URI, or null for local authenticated transfer. */
  upload_url: string | null;
}

/** A private native document the caller intends to score. */
export interface UploadSpec {
  /** Filename including the native extension. */
  filename: string;
  /** Exact number of input bytes. */
  size: number;
  /** SHA-256 of the original bytes. */
  sha256: string;
}

/** The answer to one of a scorecard's questions about one version, in one grading. */
export interface VersionCriterionResult {
  /** The question's id on the scorecard. */
  criterion_id: string;
  /** The question, copied so the note reads on its own. */
  criterion_title: string;
  /** The score given for it, 0 to 100. */
  score: number;
  /** What in the content the score rests on, or what was missing. */
  evidence: string;
  /** One change to the content that would raise this score. */
  improvement: string;
}

/** One grading of one version with one scorecard, in one check. */
export interface VersionEvaluation {
  /** The scorecard graded with. */
  scorecard_revision_id: string;
  /** Which check of the version this was: 1 when written, 2 in the final check. */
  check: number;
  /** The questions' scores averaged by their weights. Code computes it. */
  score: number;
  /** The answer to each question. */
  criterion_results: VersionCriterionResult[];
}

/** Where one version of an improvement came from. */
export type VersionOrigin = "starting" | "revised" | "fresh" | "refined";

/** One version of an improvement, of either kind, with what its scorecards said. */
export interface VersionOut {
  /** The version's id: a score run (You revise) or a written version (AI writes). */
  id: string;
  /** Where it came from. */
  origin: VersionOrigin;
  /** What it is in a few words: what a written version tries, or the scored page. */
  label: string;
  /** Its score, 0 to 100: the mean of its checks. None until judged. */
  score: number | null;
  /** Its lowest check. */
  low: number | null;
  /** Its highest check. */
  high: number | null;
  /** Agreement across successful gradings of this result. */
  agreement?: Agreement | null;
  /** How many times it was judged: 2 for a finalist after the final check. */
  checks: number;
  /** When it was written or scored. */
  created_at: string;
  /** The round it was written in; 0 for the starting version or a scored page. */
  round: number;
  /** The earlier versions it was written from. */
  parent_ids: string[];
  /** A written version's content, by field key. */
  content: Record<string, JsonValue> | null;
  /** Every grading a written version was given. */
  gradings: VersionEvaluation[];
}

/** The screen size a page is captured and judged at. */
export type Viewport = "desktop" | "phone";

/** Balance, price book and a cursor-addressable page of history. */
export interface WalletOut {
  /** Workspace credit policy. */
  billing_mode?: string;
  /** Currently available credits. */
  balance_credits: string;
  /** Whether one free research run remains. */
  free_research: boolean;
  /** Whether the current user can purchase credits. */
  owner: boolean;
  /** Available credit packs. */
  packs: CreditPack[];
  /** Stripe Checkout availability and mode. */
  checkout_mode: "disabled" | "test" | "live";
  /** Newest first: one row per job, and each grant or purchase. */
  history: Activity[];
  /** Whether the requested checkout return has been credited. */
  confirmed: boolean;
}

/** Browser-specific facts about the web page captured for scoring. */
export interface WebCaptureOut {
  /** The requested web address. */
  url: string;
  /** The address after redirects, when known. */
  final_url: string | null;
  /** Viewport used for the capture. */
  viewport: Viewport;
  /** Number of scroll positions omitted by sampling. */
  frames_skipped: number;
}

/** A web page to capture in the selected browser viewport. */
export interface WebScoringInput {
  /** Web page input. */
  kind?: "web";
  /** Web address. Omit it to use the project's website. */
  url?: string | null;
  /** Browser viewport, defaulting to desktop. */
  viewport?: Viewport | null;
}

/** Website submitted through the guarded capture pipeline. */
export interface WebSource {
  /** Source kind. */
  kind: "web";
  /** Submitted web page address. */
  url: string;
  /** The browser viewport used for this web page. */
  viewport: Viewport;
}

/** The workspace display name shown to members and invitees. */
export interface WorkspaceName {
  /** Workspace display name. */
  name: string;
}

/** A workspace the signed-in user belongs to. */
export interface WorkspaceOut {
  /** The workspace's id. */
  id: string;
  /** Canonical browser URL component. */
  url_segment?: string | null;
  /** The name shown in the app. */
  name: string;
  /** What the user may do there. */
  role: MemberRole;
  /** Whether this member, an owner, can manage the workspace's API keys. */
  manage_api_keys: boolean;
  /** Whether this is the user's own personal workspace. */
  personal: boolean;
}
