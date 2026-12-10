/**
 * Typed API client. Every call sends `Authorization: Bearer <token>` when a token is available, and turns a failed
 * answer into an `ApiError` carrying the server's plain-language `detail`.
 */
import { errorDetail } from "./guards";
import type {
  JudgeLibrary,
  JudgeEdit,
  JudgeView,
  JudgeConfiguration,
  Code,
  SessionInfo,
  UploadSpec,
  UploadSession,
  DocumentStatus,
  JoinWorkspace,
  TeamView,
  TeamInvitation,
  MemberRole,
  AgentApproval,
  AgentInventory,
  ConsentInfo,
  ImprovementLoopCreate,
  ImprovementDecision,
  ImprovementLoopOut,
  IssuedKey,
  KeyCreate,
  KeyInfo,
  CardDetail,
  CardListing,
  CardEdit,
  DirectoryPage,
  DraftOut,
  DraftRequest,
  DirectoryDetail,
  ReviewItem,
  ReviewRequest,
  SharingState,
  ShareRequest,
  WalletOut,
  CheckoutOut,
  QuoteOut,
  QuoteRequest,
  ConfigOut,
  JobOut,
  MeOut,
  CommitteeCreate,
  CommitteeEdit,
  CommitteeOut,
  NewPersona,
  PersonaDetailOut,
  PersonaOut,
  PersonaSuggestionSetOut,
  ResearchSettings,
  AddressIdentity,
  ProjectAddress,
  ProjectCreate,
  ProjectOut,
  ScorecardRunCreate,
  ContentFormatCheckOut,
  ContentFormatDefinition,
  ContentFormatOut,
  ContentFormatTemplateOut,
  ContentOptimizationDetailOut,
  ContentOptimizationOut,
  ContentOptimizationQuoteOut,
  ContentOptimizationQuoteRequest,
  ContentOptimizationRequest,
  ArchiveChange,
  CardCreate,
  TemplateOut,
  ScoreRunDetailOut,
  ScoreRunOut,
} from "./types";

/**
 * A failed API call. `status` is the HTTP status, or 0 when no response arrived at all (offline, DNS, CORS), which
 * App.tsx's retry rule treats like a 5xx: worth asking again. A 4xx is never retried.
 */
export class ApiError extends Error {
  readonly status: number;
  /** The server's plain-language `detail`, shown to the user as is. */
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

/** A failed refresh may keep the same scoped data only for transport and server failures. */
export function transientReadFailure(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 0 || error.status >= 500);
}

/** Text to show for any thrown value. Server `detail` wins. */
export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.detail;
  if (err instanceof Error && err.message) return err.message;
  return "Something went wrong. Try again.";
}

type TokenGetter = () => Promise<string | null>;
// Module state rather than React context, so `api.*` can be called from query functions anywhere. Until the auth
// layer configures it, requests go unsigned: the first one (/config) is anonymous anyway, and in dev mode
// (`auth_dev_user`) it is never configured because the backend signs every request in as a fixed local user.
let tokenGetter: TokenGetter = () => Promise.resolve(null);
let onUnauthorized: (() => void) | null = null;

/** Called by the auth layer. The getter runs before every request so the ID token stays fresh. */
export function configureAuth(getter: TokenGetter, unauthorized?: () => void): void {
  tokenGetter = getter;
  onUnauthorized = unauthorized ?? null;
}

/** Headers that sign a request in, for callers that use fetch directly (the live event stream). */
export async function authHeaders(): Promise<Record<string, string>> {
  const token = await tokenGetter();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

/** Lets the live event stream report a rejected sign-in the same way every other request does. */
export function reportUnauthorized(): void {
  onUnauthorized?.();
}

/** How `send` builds one request. */
interface RequestOptions {
  /** Only the methods the API uses; GET when unset. */
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  json?: unknown;
  /** Skip the Authorization header (only /config). */
  anonymous?: boolean;
  /** What the caller wants back, when it is not JSON (a file's bytes). An error is JSON either way. */
  accept?: string;
}

/**
 * Plain-language text for a failed status when the body carries no `detail` (an empty body, or a proxy's HTML page,
 * which `check` discards).
 */
function statusFallback(status: number): string {
  if (status === 401) return "Your session has ended. Sign in again.";
  if (status === 403) return "You do not have access to this.";
  if (status === 404) return "Not found.";
  if (status >= 500) return "The server could not complete this request. Try again shortly.";
  return `Request failed (${status}).`;
}

/** Sends one request. Resolves with any HTTP status; `check` turns errors into ApiError. */
async function send(path: string, opts: RequestOptions): Promise<Response> {
  const headers: Record<string, string> = { Accept: opts.accept ?? "application/json" };
  if (!opts.anonymous) {
    // Asked for on every request, not cached here: the auth layer refreshes the ID token when it nears expiry.
    const token = await tokenGetter();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  let body: string | undefined;
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  }

  try {
    // A relative, same-origin URL: in development Vite proxies /api to the local API (vite.config.ts).
    return await fetch(`/api${path}`, { method: opts.method ?? "GET", headers, body });
  } catch {
    // fetch rejects only when no response arrived (offline, DNS, CORS); status 0 marks that, and it is retried.
    throw new ApiError(0, "Could not reach the server. Check your connection and try again.");
  }
}

/** Passes a 2xx response through; throws ApiError with the server's message for anything else. */
async function check(res: Response): Promise<Response> {
  if (res.ok) return res;
  let body: unknown = null;
  try {
    // Read as text, then parse: a body can be read only once, and res.json() would leave nothing to fall back on.
    const text = await res.text();
    try {
      body = JSON.parse(text);
    } catch {
      // Not JSON: likely a proxy or gateway page. Do not show markup to the user.
      body = null;
    }
  } catch {
    body = null; // the connection dropped mid-body; the status alone still says what happened
  }
  // A rejected token ends the session for every request, so the auth layer's handler is told, not only this caller.
  // AuthProvider's handler signs out of Firebase; in dev mode none is registered, as there is no session to end.
  if (res.status === 401) onUnauthorized?.();
  throw new ApiError(res.status, errorDetail(body, statusFallback(res.status)));
}

/** A request whose answer is JSON of type T. */
async function getJson<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await check(await send(path, opts));
  // Trusted, not validated: the types are generated from the API's own schema.
  return (await res.json()) as T;
}

/**
 * A request whose answer has no body: a 204, as a DELETE gives. Resolves once the server has done it; a failed
 * answer throws the same ApiError as any other call.
 */
async function noContent(path: string, opts: RequestOptions = {}): Promise<void> {
  // Nothing is read from a successful answer: there is nothing in it, and `res.json()` would throw on the empty body.
  await check(await send(path, opts));
}

/**
 * A request whose answer is a file's bytes (a capture's PDF). It goes through the same signed `send` as every other
 * call, which is why a file behind sign-in is fetched here instead of being linked to: a plain link carries no
 * Authorization header.
 */
async function getBlob(path: string, accept: string): Promise<Blob> {
  // JSON stays acceptable, so a refusal still arrives as `{detail}` for `check` to read.
  const res = await check(await send(path, { accept: `${accept}, application/json` }));
  return res.blob();
}

// Every id put into a path is encoded, so an id containing "/" or "?" cannot change which route is called.
const enc = encodeURIComponent;

/** The web app's calls to the API (the live event stream is opened separately, in live.ts). */
const sharePath = (project: string, persona: string) => `/projects/${enc(project)}/personas/${enc(persona)}/sharing`;

const teamPath = (workspace: string) => `/workspaces/${enc(workspace)}/team`;

export const api = {
  workspaceAddress: (workspace: string) => getJson<AddressIdentity>(`/workspaces/${enc(workspace)}/address`),
  projectAddress: (project: string, resources: URLSearchParams) =>
    getJson<ProjectAddress>(`/projects/${enc(project)}/address?${resources}`),
  team: (workspace: string) => getJson<TeamView>(teamPath(workspace)),
  renameWorkspace: (workspace: string, name: string) =>
    noContent(teamPath(workspace), { method: "PATCH", json: { name } }),
  inviteTeammate: (workspace: string, email: string) =>
    getJson<TeamInvitation>(teamPath(workspace) + "/invitations", { method: "POST", json: { email } }),
  revokeInvitation: (workspace: string, token: string) =>
    noContent(teamPath(workspace) + "/invitations/" + enc(token), { method: "DELETE" }),
  changeRole: (workspace: string, user_id: string, role: MemberRole) =>
    noContent(teamPath(workspace) + "/members/" + enc(user_id), { method: "PATCH", json: { role } }),
  removeMember: (workspace: string, user_id: string) =>
    noContent(teamPath(workspace) + "/members/" + enc(user_id), { method: "DELETE" }),
  previewInvitation: (token: string) => getJson<JoinWorkspace>("/invitations/" + enc(token)),
  joinWorkspace: (token: string) => getJson<JoinWorkspace>("/invitations/" + enc(token), { method: "POST" }),
  approveTerminal: (challenge: string) => getJson<Code>("/cli/approve", { method: "POST", json: { challenge } }),
  cliSessions: () => getJson<SessionInfo[]>("/cli/sessions"),
  disconnectTerminal: (id: string) => noContent(`/cli/sessions/${enc(id)}`, { method: "DELETE" }),
  agentConsent: (ticket: string) => getJson<ConsentInfo>(`/agent-consent/${enc(ticket)}`),
  agentConnections: (workspace: string) => getJson<AgentInventory>(`/workspaces/${enc(workspace)}/agent-connections`),
  approveAgent: (workspace: string, json: AgentApproval) =>
    getJson<string>(`/workspaces/${enc(workspace)}/agent-connections`, { method: "POST", json }),
  revokeAgent: (workspace: string, id: string) =>
    noContent(`/workspaces/${enc(workspace)}/agent-connections/${enc(id)}`, { method: "DELETE" }),
  apiKeys: (workspace: string) => getJson<KeyInfo[]>(`/workspaces/${workspace}/api-keys`),
  issueKey: (workspace: string, json: KeyCreate) =>
    getJson<IssuedKey>(`/workspaces/${workspace}/api-keys`, { method: "POST", json }),
  rotateKey: (workspace: string, id: string) =>
    getJson<IssuedKey>(`/workspaces/${workspace}/api-keys/${id}/rotate`, { method: "POST" }),
  revokeKey: (workspace: string, id: string) =>
    noContent(`/workspaces/${workspace}/api-keys/${id}`, { method: "DELETE" }),
  judges: (workspace: string) => getJson<JudgeLibrary>(`/workspaces/${enc(workspace)}/judges`),
  projectJudges: (project: string) => getJson<JudgeLibrary>(`/projects/${enc(project)}/judges`),
  previewJudge: (workspace: string, config: JudgeConfiguration) =>
    getJson<string>(`/workspaces/${enc(workspace)}/judges/preview`, { method: "POST", json: config }),
  saveJudge: (workspace: string, body: JudgeEdit, id?: string) =>
    getJson<JudgeView>(`/workspaces/${enc(workspace)}/judges${id ? "/" + enc(id) : ""}`, {
      method: id ? "PUT" : "POST",
      json: body,
    }),
  billing: (workspace: string, purchase: string | null, before?: number) =>
    getJson<WalletOut>(
      `/workspaces/${enc(workspace)}/billing?purchase=${enc(purchase ?? "")}${before === undefined ? "" : `&before=${before}`}`,
    ),
  checkout: (workspace: string, pack: string, requestId: string) =>
    getJson<CheckoutOut>(`/workspaces/${enc(workspace)}/billing/checkout`, {
      method: "POST",
      json: { pack, request_id: requestId },
    }),
  quote: (project: string, body: QuoteRequest) =>
    getJson<QuoteOut>(`/projects/${enc(project)}/billing/quote`, { method: "POST", json: body }),
  config: () => getJson<ConfigOut>("/config", { anonymous: true }),
  directory: () => getJson<DirectoryPage>("/persona-directory"),
  directoryEntry: (key: string) => getJson<DirectoryDetail>(`/persona-directory/${enc(key)}`),
  reviews: () => getJson<ReviewItem[]>("/persona-directory/review"),
  review: (key: string, json: ReviewRequest) =>
    noContent(`/persona-directory/review/${enc(key)}`, { method: "POST", json }),
  sharing: (project: string, persona: string) => getJson<SharingState>(sharePath(project, persona)),
  share: (project: string, persona: string, channel: "link" | "submit", json: ShareRequest) =>
    getJson<SharingState>(`${sharePath(project, persona)}/${channel}`, { method: "POST", json }),
  revoke: (project: string, persona: string) => noContent(`${sharePath(project, persona)}/link`, { method: "DELETE" }),
  importPersona: (project: string, key: string, snapshotVersion: string, request: string) =>
    getJson<PersonaOut>(
      `/projects/${enc(project)}/personas/import/${enc(key)}?snapshot_version=${enc(snapshotVersion)}&request_id=${enc(request)}`,
      { method: "POST" },
    ),
  me: () => getJson<MeOut>("/me"),
  projects: (workspace: string) => getJson<ProjectOut[]>(`/workspaces/${enc(workspace)}/projects`),
  createProject: (workspace: string, body: ProjectCreate) =>
    getJson<ProjectOut>(`/workspaces/${enc(workspace)}/projects`, { method: "POST", json: body }),
  project: (project: string) => getJson<ProjectOut>(`/projects/${enc(project)}`),
  // Personas: the people a project's product is for. Oldest first.
  personas: (project: string) => getJson<PersonaOut[]>(`/projects/${enc(project)}/personas`),
  // The creation wizard's one call: creates the persona and starts researching the sections it chose. A retry with
  // the same request id returns the persona already made. Refused with a 409 and a sentence, having written nothing.
  newPersona: (project: string, body: NewPersona) =>
    getJson<PersonaOut>(`/projects/${enc(project)}/personas/wizard`, { method: "POST", json: body }),
  // Personas the model suggests for the product: the newest run and its candidates, and starting a run.
  personaSuggestions: (project: string) =>
    getJson<PersonaSuggestionSetOut>(`/projects/${enc(project)}/personas/suggestions`),
  suggestPersonas: (project: string) =>
    getJson<JobOut>(`/projects/${enc(project)}/personas/suggestions`, { method: "POST" }),
  deletePersona: (project: string, persona: string) =>
    noContent(`/projects/${enc(project)}/personas/${enc(persona)}`, { method: "DELETE" }),
  setPersonaFavorite: (project: string, persona: string, favorited: boolean) =>
    noContent(`/projects/${enc(project)}/personas/${enc(persona)}/favorite`, { method: "PATCH", json: { favorited } }),
  // Committees: named groups of the project's personas, each with its own authoring weight.
  committees: (project: string) => getJson<CommitteeOut[]>(`/projects/${enc(project)}/committees`),
  committee: (project: string, committee: string) =>
    getJson<CommitteeOut>(`/projects/${enc(project)}/committees/${enc(committee)}`),
  createCommittee: (project: string, body: CommitteeCreate) =>
    getJson<CommitteeOut>(`/projects/${enc(project)}/committees`, { method: "POST", json: body }),
  updateCommittee: (project: string, committee: string, body: CommitteeEdit) =>
    getJson<CommitteeOut>(`/projects/${enc(project)}/committees/${enc(committee)}`, { method: "PATCH", json: body }),
  deleteCommittee: (project: string, committee: string) =>
    noContent(`/projects/${enc(project)}/committees/${enc(committee)}`, { method: "DELETE" }),
  // One persona with its current research: what a web search found people in this role say, with its sources.
  persona: (project: string, persona: string) =>
    getJson<PersonaDetailOut>(`/projects/${enc(project)}/personas/${enc(persona)}`),
  // Starts a research run. The answer is its job; from then on the job's progress is on the persona
  // (`research_job`). Refused with a 409 and a sentence when one is already under way or the day's runs are used.
  generateCharacter: (project: string, persona: string) =>
    getJson<JobOut>(`/projects/${enc(project)}/personas/${enc(persona)}/character`, { method: "POST" }),
  startResearch: (project: string, persona: string, quote?: string, settings?: ResearchSettings) =>
    getJson<JobOut>(
      `/projects/${enc(project)}/personas/${enc(persona)}/research${quote ? `?quote_id=${enc(quote)}` : ""}`,
      { method: "POST", json: settings },
    ),
  // Scorecards: what a page is judged by, each with who judges it. `persona` narrows to the cards it judges.
  scorecards: (project: string, persona?: string) =>
    getJson<CardListing[]>(`/projects/${enc(project)}/scorecards${persona ? `?persona=${enc(persona)}` : ""}`),
  scorecardTemplates: (project: string) => getJson<TemplateOut[]>(`/projects/${enc(project)}/scorecards/templates`),
  // The builder's routes: create from the wizard, archive or restore.
  createScorecard: (project: string, body: CardCreate) =>
    getJson<CardDetail>(`/projects/${enc(project)}/scorecards`, { method: "POST", json: body }),
  // A described card's proposed questions: start the job, then read it until its questions arrive.
  draftScorecard: (project: string, body: DraftRequest) =>
    getJson<JobOut>(`/projects/${enc(project)}/scorecards/drafts`, { method: "POST", json: body }),
  scorecardDraft: (project: string, job: string) =>
    getJson<DraftOut>(`/projects/${enc(project)}/scorecards/drafts/by-job/${enc(job)}`),
  archiveScorecard: (project: string, card: string, body: ArchiveChange) =>
    getJson<CardDetail>(`/projects/${enc(project)}/scorecards/${enc(card)}/archive`, { method: "POST", json: body }),
  scorecard: (project: string, card: string) =>
    getJson<CardDetail>(`/projects/${enc(project)}/scorecards/${enc(card)}`),
  // The avatar of a card that has none: 409 when it has one, one is being drawn or the workspace is at its cap.
  drawScorecardAvatar: (project: string, card: string) =>
    getJson<JobOut>(`/projects/${enc(project)}/scorecards/${enc(card)}/avatar`, { method: "POST" }),
  saveScorecard: (project: string, card: string, body: CardEdit) =>
    getJson<CardDetail>(`/projects/${enc(project)}/scorecards/${enc(card)}/revisions`, { method: "POST", json: body }),
  // Scoring runs: the personas grading one page. Newest first; one run carries its capture and evaluations.
  improvementLoops: (project: string) => getJson<ImprovementLoopOut[]>(`/projects/${enc(project)}/improvement-loops`),
  createImprovementLoop: (project: string, body: ImprovementLoopCreate) =>
    getJson<ImprovementLoopOut>(`/projects/${enc(project)}/improvement-loops`, { method: "POST", json: body }),
  recordImprovementDecision: (project: string, loop: string, body: ImprovementDecision) =>
    getJson<ImprovementLoopOut>(`/projects/${enc(project)}/improvement-loops/${enc(loop)}/decision`, {
      method: "POST",
      json: body,
    }),
  // Content optimization: the formats content can take, and the optimizations that write and judge candidates.
  formatTemplates: (project: string) =>
    getJson<ContentFormatTemplateOut[]>(`/projects/${enc(project)}/content-formats/templates`),
  formats: (project: string) => getJson<ContentFormatOut[]>(`/projects/${enc(project)}/content-formats`),
  /** The format as the server would keep it, each field with its key; refused with the reason if it cannot be. */
  checkFormat: (project: string, body: ContentFormatDefinition) =>
    getJson<ContentFormatCheckOut>(`/projects/${enc(project)}/content-formats/check`, { method: "POST", json: body }),
  saveFormat: (project: string, body: ContentFormatDefinition) =>
    getJson<ContentFormatOut>(`/projects/${enc(project)}/content-formats`, { method: "POST", json: body }),
  deleteFormat: (project: string, format: string) =>
    noContent(`/projects/${enc(project)}/content-formats/${enc(format)}`, { method: "DELETE" }),
  quoteOptimization: (project: string, body: ContentOptimizationQuoteRequest) =>
    getJson<ContentOptimizationQuoteOut>(`/projects/${enc(project)}/content-optimizations/quote`, {
      method: "POST",
      json: body,
    }),
  optimizations: (project: string) =>
    getJson<ContentOptimizationOut[]>(`/projects/${enc(project)}/content-optimizations`),
  startOptimization: (project: string, body: ContentOptimizationRequest) =>
    getJson<ContentOptimizationOut>(`/projects/${enc(project)}/content-optimizations`, { method: "POST", json: body }),
  optimization: (project: string, optimization: string) =>
    getJson<ContentOptimizationDetailOut>(`/projects/${enc(project)}/content-optimizations/${enc(optimization)}`),
  scoreRuns: (project: string) => getJson<ScoreRunOut[]>(`/projects/${enc(project)}/score-runs`),
  /** The runs graded with any revision of one scorecard, newest first. */
  scorecardRuns: (project: string, scorecardId: string) =>
    getJson<ScoreRunOut[]>(`/projects/${enc(project)}/score-runs?scorecard_id=${enc(scorecardId)}`),
  createScoreRun: (project: string, body: ScorecardRunCreate) =>
    getJson<ScoreRunOut>(`/projects/${enc(project)}/score-runs`, { method: "POST", json: body }),
  scoreRun: (project: string, run: string) =>
    getJson<ScoreRunDetailOut>(`/projects/${enc(project)}/score-runs/${enc(run)}`),
  // The screenshots a run was graded on, one per PDF page.
  beginDocument: (project: string, body: UploadSpec) =>
    getJson<UploadSession>(`/projects/${enc(project)}/documents`, { method: "POST", json: body }),
  resumeDocument: (project: string, id: string, body: UploadSpec) =>
    getJson<UploadSession>(`/projects/${enc(project)}/documents/${enc(id)}/transfer`, { method: "POST", json: body }),
  completeDocument: (project: string, id: string) =>
    getJson<DocumentStatus>(`/projects/${enc(project)}/documents/${enc(id)}/complete`, { method: "POST" }),
  documentStatus: (project: string, id: string) =>
    getJson<DocumentStatus>(`/projects/${enc(project)}/documents/${enc(id)}`),
  originalDocument: (project: string, id: string) =>
    getBlob(`/projects/${enc(project)}/documents/${enc(id)}/original`, "application/octet-stream"),
  documentCover: (project: string, id: string) =>
    getBlob(`/projects/${enc(project)}/documents/${enc(id)}/cover`, "image/webp"),
  runCover: (project: string, run: string) =>
    getBlob(`/projects/${enc(project)}/score-runs/${enc(run)}/cover`, "image/webp"),
  scoringEvidencePdf: (project: string, evidenceId: string) =>
    getBlob(`/projects/${enc(project)}/scoring-evidence/${enc(evidenceId)}/pdf`, "application/pdf"),
};

/**
 * Query keys for TanStack Query, one factory per resource so every screen names the same data the same way.
 * Everything that belongs to one project sits under ["project", id], which is what the live event stream marks
 * stale (liveEvents.ts).
 */
export const keys = {
  config: ["config"] as const,
  me: ["me"] as const,
  // Not under "project": the list belongs to the workspace, and a new project has no stream of its own yet.
  projects: (workspace: string) => ["workspace", workspace, "projects"] as const,
  project: (project: string) => ["project", project] as const,
  // The third part of each key below is the name liveEvents.ts (`PARTS`) matches a topic against; keep them in step.
  personas: (project: string) => ["project", project, "personas"] as const,
  personaSuggestions: (project: string) => ["project", project, "persona-suggestions"] as const,
  // Under the list's key, so whatever marks the list stale (research starting, moving on or ending) marks each
  // open persona stale too.
  persona: (project: string, persona: string) => ["project", project, "personas", persona] as const,
  // Under the personas key too: committees change on the personas topic, and when a persona is removed.
  committees: (project: string) => ["project", project, "personas", "committees"] as const,
  committee: (project: string, committee: string) => ["project", project, "personas", "committees", committee] as const,
  scorecards: (project: string) => ["project", project, "scorecards"] as const,
  personaScorecards: (project: string, persona: string) =>
    ["project", project, "scorecards", "persona", persona] as const,
  scorecardTemplates: (project: string) => ["project", project, "scorecards", "templates"] as const,
  scorecardDraft: (project: string, job: string) => ["project", project, "scorecards", "drafts", job] as const,
  scorecard: (project: string, card: string) => ["project", project, "scorecards", card] as const,
  improvementLoops: (project: string) => ["project", project, "improvement-loops"] as const,
  scoreRuns: (project: string) => ["project", project, "score-runs"] as const,
  formats: (project: string) => ["project", project, "content-formats"] as const,
  formatTemplates: (project: string) => ["project", project, "content-formats", "templates"] as const,
  optimizations: (project: string) => ["project", project, "content-optimizations"] as const,
  optimization: (project: string, optimization: string) =>
    ["project", project, "content-optimizations", optimization] as const,
  scorecardRuns: (project: string, scorecardId: string) =>
    ["project", project, "score-runs", "scorecard", scorecardId] as const,
  // Under the list's key, so whatever marks the list stale (a new run, progress) marks each open run stale too.
  scoreRun: (project: string, run: string) => ["project", project, "score-runs", run] as const,
};
