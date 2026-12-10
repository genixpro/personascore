/**
 * The rules for live updates, kept free of React and the network so they can be tested alone.
 *
 * The server streams small notices ("project changed, seq 812"), never data. Each notice only
 * marks queries stale; TanStack Query refetches them through the normal API. So a notice that
 * arrives twice, late or out of order can never put wrong data on screen: the worst case is a
 * redundant refetch. A gap in the sequence numbers means something was missed, and the whole
 * project is refetched.
 */
import type { Query, QueryKey } from "@tanstack/react-query";

/**
 * What a "change" notice says changed. Must match the topics personascore/general/backend/events/log.py sends
 * (`TOPIC_OF`); a module that adds a topic there adds it here and names its query-key parts in PARTS.
 */
export type Topic = "project" | "personas" | "score_runs" | "jobs" | "scoring_evidence" | "scorecards" | "improvements";
const TOPICS: ReadonlySet<string> = new Set<Topic>([
  "project",
  "personas",
  "score_runs",
  "jobs",
  "scoring_evidence",
  "scorecards",
  "improvements",
]);

/** One parsed server message; the three kinds are described in personascore/general/backend/api/events.py. */
export type LiveMessage =
  | { kind: "hello"; seq: number }
  | { kind: "change"; seq: number; topics: Topic[] }
  | { kind: "reset"; seq: number | null };

/** What the client should do about one or more messages. */
export type LiveAction =
  | { type: "sync" } // first contact: refresh anything fetched before the stream opened
  | { type: "invalidate"; topics: Topic[] }
  | { type: "refetchAll" };

/** Parses one SSE message. Returns null for anything malformed or unknown. */
export function parseMessage(event: string, data: string): LiveMessage | null {
  let body: unknown;
  try {
    body = JSON.parse(data);
  } catch {
    return null; // a bad message is skipped; the stream stays open
  }
  if (typeof body !== "object" || body === null) return null;
  const b = body as { seq?: unknown; topics?: unknown };
  // A seq is a non-negative integer; anything else counts as missing, so it can never move the tracker backwards
  // or open a false gap.
  const seq = typeof b.seq === "number" && Number.isInteger(b.seq) && b.seq >= 0 ? b.seq : null;
  if (event === "hello") return seq === null ? null : { kind: "hello", seq };
  // A reset is acted on even without a seq: refetching everything is always safe.
  if (event === "reset") return { kind: "reset", seq };
  if (event === "change") {
    if (seq === null || !Array.isArray(b.topics)) return null;
    // Topics this build does not know (from a newer server) are dropped, not the whole message: its seq still counts.
    const topics = b.topics.filter((t): t is Topic => TOPICS.has(t as string));
    return { kind: "change", seq, topics };
  }
  return null;
}

/** Tracks the last sequence number seen for one project and turns messages into actions. */
export class SeqTracker {
  /** The highest seq applied; sent back as Last-Event-ID on reconnect (live.ts). Null before the first message. */
  last: number | null = null;
  /** Whether the first contact has happened; only that first hello needs a "sync". */
  private synced = false;

  /** The action one message calls for, or null when it needs none (a duplicate, a reconnect's hello). */
  apply(msg: LiveMessage): LiveAction | null {
    switch (msg.kind) {
      case "hello":
        // On a reconnect the server replays what was missed after this, so nothing to do.
        if (this.synced) return null;
        this.synced = true;
        this.last = msg.seq;
        return { type: "sync" };
      case "reset":
        // The server could not replay what was missed. Start counting again from its number (null if it sent none,
        // which accepts whatever seq comes next without calling it a gap).
        this.synced = true;
        this.last = msg.seq;
        return { type: "refetchAll" };
      case "change": {
        if (this.last !== null && msg.seq <= this.last) return null; // already seen
        // Seqs are consecutive per project (a counter in personascore/general/backend/events/log.py), so a jump means
        // notices were lost: only a full refetch is sure to cover them.
        const gap = this.last !== null && msg.seq > this.last + 1;
        this.last = msg.seq;
        this.synced = true;
        if (gap) return { type: "refetchAll" };
        return msg.topics.length ? { type: "invalidate", topics: msg.topics } : null;
      }
    }
  }
}

/**
 * Collects actions for `delayMs` and hands over one merged action, so a burst of notices
 * becomes one round of refetches. A full refetch absorbs any topic invalidations.
 */
export class ActionBatcher {
  private topics = new Set<Topic>();
  private all = false;
  private sync = false;
  private timer: ReturnType<typeof setTimeout> | null = null;

  constructor(
    private readonly run: (actions: LiveAction[]) => void,
    private readonly delayMs = 250,
  ) {}

  /** Adds an action to the current batch, starting the batch's timer if it is the first. */
  push(action: LiveAction | null): void {
    if (!action) return;
    if (action.type === "refetchAll") this.all = true;
    else if (action.type === "sync") this.sync = true;
    else for (const t of action.topics) this.topics.add(t);
    // The timer starts with the first action and is not pushed back by later ones, so a steady trickle of notices
    // still flushes every `delayMs` instead of waiting for a pause that may never come.
    this.timer ??= setTimeout(() => this.flush(), this.delayMs);
  }

  /** Hands over the merged batch now and starts a new one. Public so tests can flush without waiting. */
  flush(): void {
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
    const out: LiveAction[] = [];
    if (this.all) out.push({ type: "refetchAll" });
    else {
      if (this.sync) out.push({ type: "sync" });
      // Sorted so the merged action is the same whatever order the notices arrived in.
      if (this.topics.size) out.push({ type: "invalidate", topics: [...this.topics].sort() });
    }
    this.topics.clear();
    this.all = this.sync = false;
    if (out.length) this.run(out);
  }

  /** Drops the pending batch without running it (the stream's owner unmounted). */
  cancel(): void {
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
  }
}

/** Parts of a project's query keys (after ["project", id]) that each topic makes stale. */
// Must follow the key shapes in client.ts (`keys`). "project" has no parts of its own: every change already
// refreshes the project itself (see matchesAction).
const PARTS: Record<Topic, readonly string[]> = {
  project: [],
  // The list of personas and every open persona share the "personas" part (client.ts `keys.personas`,
  // `keys.persona`). Research writes its findings under this topic too.
  personas: ["personas", "scorecards"],
  // A scoring run is shown with its job's progress and its capture, so a change to any of the three refreshes the
  // runs: the list and every open run share the "score-runs" part (client.ts `keys.scoreRuns`, `keys.scoreRun`).
  // A You revise improvement's versions are its page's later scores, so a new score refreshes improvements too.
  score_runs: ["score-runs", "improvements"],
  // A job is a scoring run's, a persona's research or an AI improvement's, and the notice does not say which. A
  // research run's progress is shown on its persona (`research_job`), and a new stage writes only the job, so
  // "jobs" must reach the personas and the improvements as well as the runs.
  jobs: ["score-runs", "personas", "improvements"],
  scoring_evidence: ["score-runs"],
  // A new revision changes both the list and the current-version link on an older card.
  scorecards: ["scorecards"],
  // An improvement started or decided, or a version written or judged: the list (its best score) and every open
  // improvement share the part (client.ts `keys.improvements`, `keys.improvement`).
  improvements: ["improvements"],
};

/** The `<part>` of a query key under this project: undefined for another project's or a global key, null for the project. */
function projectPart(key: QueryKey, projectId: string): string | null | undefined {
  if (key[0] !== "project" || key[1] !== projectId) return undefined; // not this project
  return key.length === 2 ? null : String(key[2]); // null: the project itself
}

/**
 * A query filter for "what should refetch". Every change refreshes the project itself, since its
 * header shows its name; "project" also refreshes the lists of projects.
 */
export function matchesAction(action: LiveAction, projectId: string, openedAt: number): (q: Query) => boolean {
  return (q) => {
    // A list of projects belongs to its workspace (["workspace", id, "projects"]), not to this project, so it is
    // matched here: only a "project" change (a write to the projects collection) touches it. The stream does not
    // say which workspace, so every cached list is marked; only the ones on screen refetch.
    if (action.type === "invalidate" && q.queryKey[0] === "workspace" && q.queryKey[2] === "projects") {
      return action.topics.includes("project");
    }
    const part = projectPart(q.queryKey, projectId);
    if (part === undefined) return false;
    if (action.type === "refetchAll") return true;
    // First contact: anything fetched after the stream opened is already current; only older data may have missed
    // changes, so only it is refetched.
    if (action.type === "sync") return q.state.dataUpdatedAt < openedAt;
    if (part === null) return true;
    return action.topics.some((t) => PARTS[t].includes(part));
  };
}
