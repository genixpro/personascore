// @module-tag unit
/**
 * The live-update rules (liveEvents.ts) without a network: how server notices are parsed, how sequence numbers
 * turn into "refetch this" or "refetch everything", how a burst is batched, and which cached queries each action
 * marks stale.
 */
import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { retryDelay } from "./live";
import {
  ActionBatcher,
  SeqTracker,
  matchesAction,
  parseMessage,
  type LiveAction,
  type LiveMessage,
} from "./liveEvents";

const change = (seq: number, ...topics: string[]) => parseMessage("change", JSON.stringify({ seq, topics }))!;

describe("parseMessage", () => {
  it("reads the three kinds and drops unknown topics", () => {
    expect(parseMessage("hello", '{"seq":4}'), "a hello carries the latest seq").toEqual({ kind: "hello", seq: 4 });
    expect(parseMessage("reset", '{"seq":9}'), "a reset carries the seq to restart from").toEqual({
      kind: "reset",
      seq: 9,
    });
    expect(change(5, "project", "secrets"), "a topic this build does not know is dropped, the seq kept").toEqual({
      kind: "change",
      seq: 5,
      topics: ["project"],
    });
  });

  it("keeps every topic the server sends for personas and scoring", () => {
    expect(
      change(6, "personas", "score_runs", "jobs", "scoring_evidence", "scorecards", "improvements"),
      "each is a topic this build acts on",
    ).toEqual({
      kind: "change",
      seq: 6,
      topics: ["personas", "score_runs", "jobs", "scoring_evidence", "scorecards", "improvements"],
    });
  });

  it("ignores malformed or unknown messages", () => {
    expect(parseMessage("", ""), "the retry hint and keep-alive comments").toBeNull();
    expect(parseMessage("change", "not json"), "a body that is not JSON").toBeNull();
    expect(parseMessage("change", '{"seq":-1,"topics":[]}'), "a negative seq").toBeNull();
    expect(parseMessage("change", '{"seq":1.5,"topics":[]}'), "a fractional seq").toBeNull();
    expect(parseMessage("hello", "{}"), "a hello without a seq").toBeNull();
    expect(parseMessage("surprise", '{"seq":1}'), "an event kind this build does not know").toBeNull();
  });
});

describe("SeqTracker", () => {
  const run = (msgs: LiveMessage[]) => {
    const t = new SeqTracker();
    return { actions: msgs.map((m) => t.apply(m)), last: t.last };
  };

  it("syncs once on first contact, then invalidates per change", () => {
    const { actions, last } = run([{ kind: "hello", seq: 3 }, change(4, "project"), change(5, "project")]);
    expect(actions, "one sync, then one invalidation per notice").toEqual([
      { type: "sync" },
      { type: "invalidate", topics: ["project"] },
      { type: "invalidate", topics: ["project"] },
    ]);
    expect(last, "the tracker resumes after the last notice applied").toBe(5);
  });

  it("ignores duplicates and replays it has already seen", () => {
    const { actions, last } = run([
      { kind: "hello", seq: 3 },
      change(4, "project"),
      change(4, "project"),
      change(2, "project"),
    ]);
    expect(actions.slice(2), "a repeated or older seq needs no action").toEqual([null, null]);
    expect(last, "an older seq never moves the tracker back").toBe(4);
  });

  it("treats a skipped number as missed data and refetches everything", () => {
    const { actions } = run([{ kind: "hello", seq: 3 }, change(6, "project"), change(7, "project")]);
    expect(actions.slice(1), "the gap forces a full refetch; the next notice is ordinary again").toEqual([
      { type: "refetchAll" },
      { type: "invalidate", topics: ["project"] },
    ]);
  });

  it("does not resync on a reconnect's hello; the replay that follows carries the changes", () => {
    const { actions } = run([{ kind: "hello", seq: 3 }, { kind: "hello", seq: 5 }, change(4, "project")]);
    expect(actions, "the second hello does nothing; the replayed notice invalidates").toEqual([
      { type: "sync" },
      null,
      { type: "invalidate", topics: ["project"] },
    ]);
  });

  it("refetches everything on reset and carries on from its number", () => {
    const { actions, last } = run([{ kind: "hello", seq: 1 }, { kind: "reset", seq: 250 }, change(251, "project")]);
    expect(actions.slice(1), "a reset is a full refetch; counting restarts at its seq").toEqual([
      { type: "refetchAll" },
      { type: "invalidate", topics: ["project"] },
    ]);
    expect(last, "the notice after the reset is consecutive with it").toBe(251);
  });

  it("needs no action for a change whose topics this build does not know, but still counts its seq", () => {
    const { actions, last } = run([{ kind: "hello", seq: 1 }, change(2, "from-a-newer-server"), change(3, "project")]);
    expect(actions.slice(1), "no refetch for the unknown topic, and no false gap after it").toEqual([
      null,
      { type: "invalidate", topics: ["project"] },
    ]);
    expect(last, "the unknown notice's seq was applied").toBe(3);
  });
});

describe("ActionBatcher", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("turns a burst of 500 notices into one round of refetches", () => {
    const rounds: LiveAction[][] = [];
    const b = new ActionBatcher((a) => rounds.push(a), 250);
    for (let i = 0; i < 500; i++) b.push({ type: "invalidate", topics: ["project"] });
    b.push(null);
    expect(rounds, "nothing runs before the batch's delay has passed").toEqual([]);
    vi.advanceTimersByTime(250);
    expect(rounds, "one merged action for the whole burst").toEqual([[{ type: "invalidate", topics: ["project"] }]]);
  });

  it("lets a full refetch absorb everything else in the batch", () => {
    const rounds: LiveAction[][] = [];
    const b = new ActionBatcher((a) => rounds.push(a), 250);
    b.push({ type: "sync" });
    // oxlint-disable-next-line unicorn/prefer-single-call -- ActionBatcher.push takes one action, unlike Array#push
    b.push({ type: "invalidate", topics: ["project"] });
    // oxlint-disable-next-line unicorn/prefer-single-call -- ActionBatcher.push takes one action, unlike Array#push
    b.push({ type: "refetchAll" });
    vi.advanceTimersByTime(250);
    expect(rounds, "a full refetch covers the sync and the topic").toEqual([[{ type: "refetchAll" }]]);
  });

  it("does nothing after cancel", () => {
    const rounds: LiveAction[][] = [];
    const b = new ActionBatcher((a) => rounds.push(a), 250);
    b.push({ type: "invalidate", topics: ["project"] });
    b.cancel();
    vi.advanceTimersByTime(1000);
    expect(rounds, "a cancelled batch never runs").toEqual([]);
  });
});

describe("matchesAction", () => {
  /** The cached keys an action marks stale while following project p1, as sorted JSON strings. */
  const keysOf = (action: LiveAction, openedAt = 0) => {
    const qc = new QueryClient();
    const at = (key: unknown[], updatedAt: number) => qc.setQueryData(key, 1, { updatedAt });
    at(["me"], 100);
    at(["workspace", "o1", "projects"], 100);
    at(["project", "p1"], 100);
    at(["project", "p1", "personas"], 100);
    at(["project", "p1", "personas", "pers_1"], 100);
    at(["project", "p2"], 100);
    at(["project", "p1", "targets"], 900);
    at(["project", "p1", "scorecards"], 900);
    at(["project", "p1", "scorecards", "card_1"], 900);
    at(["project", "p1", "score-runs"], 100);
    at(["project", "p1", "score-runs", "run_1"], 100);
    at(["project", "p2", "score-runs"], 100);
    at(["project", "p1", "improvements"], 100);
    at(["project", "p1", "improvements", "imp_1"], 100);
    return qc
      .getQueryCache()
      .findAll({ predicate: matchesAction(action, "p1", openedAt) })
      .map((q) => JSON.stringify(q.queryKey))
      .sort();
  };

  it("refreshes the project itself and the lists of projects on a project change, and nothing under it", () => {
    expect(
      keysOf({ type: "invalidate", topics: ["project"] }),
      "the project and its workspace's list; parts of the project belong to other topics",
    ).toEqual(['["project","p1"]', '["workspace","o1","projects"]']);
  });

  it("refetches everything under the project on a full refetch, and never another project", () => {
    const all = keysOf({ type: "refetchAll" });
    expect(all, "every key under the followed project, and only those").toEqual([
      '["project","p1","improvements","imp_1"]',
      '["project","p1","improvements"]',
      '["project","p1","personas","pers_1"]',
      '["project","p1","personas"]',
      '["project","p1","score-runs","run_1"]',
      '["project","p1","score-runs"]',
      '["project","p1","scorecards","card_1"]',
      '["project","p1","scorecards"]',
      '["project","p1","targets"]',
      '["project","p1"]',
    ]);
  });

  it("refreshes the list of personas, every open persona and the project above them on a personas change", () => {
    expect(
      keysOf({ type: "invalidate", topics: ["personas"] }),
      "the list and the open persona share the personas part of their keys; scoring runs are another topic",
    ).toEqual([
      '["project","p1","personas","pers_1"]',
      '["project","p1","personas"]',
      '["project","p1","scorecards","card_1"]',
      '["project","p1","scorecards"]',
      '["project","p1"]',
    ]);
  });

  it("refreshes the list of scoring runs and every open run on a scoring_evidence change", () => {
    expect(
      keysOf({ type: "invalidate", topics: ["scoring_evidence"] }),
      "a run shows its capture, so the topic reaches the runs",
    ).toEqual(['["project","p1","score-runs","run_1"]', '["project","p1","score-runs"]', '["project","p1"]']);
  });

  it("refreshes the runs and the improvements on a score_runs change, since a new score may be a new version", () => {
    expect(keysOf({ type: "invalidate", topics: ["score_runs"] })).toEqual([
      '["project","p1","improvements","imp_1"]',
      '["project","p1","improvements"]',
      '["project","p1","score-runs","run_1"]',
      '["project","p1","score-runs"]',
      '["project","p1"]',
    ]);
  });

  it("refreshes the list of improvements and every open one when a version is written or judged", () => {
    expect(keysOf({ type: "invalidate", topics: ["improvements"] }), "the list and the open one share a part").toEqual([
      '["project","p1","improvements","imp_1"]',
      '["project","p1","improvements"]',
      '["project","p1"]',
    ]);
  });

  it("refreshes everything that shows a job's progress on a jobs change", () => {
    expect(
      keysOf({ type: "invalidate", topics: ["jobs"] }),
      "a scoring run's job is on the run, a research run's on its persona, an AI improvement's on the improvement",
    ).toEqual([
      '["project","p1","improvements","imp_1"]',
      '["project","p1","improvements"]',
      '["project","p1","personas","pers_1"]',
      '["project","p1","personas"]',
      '["project","p1","score-runs","run_1"]',
      '["project","p1","score-runs"]',
      '["project","p1"]',
    ]);
  });

  it("refreshes the library and open revisions when a scorecard changes", () => {
    expect(keysOf({ type: "invalidate", topics: ["scorecards"] }), "current revisions can change").toEqual([
      '["project","p1","scorecards","card_1"]',
      '["project","p1","scorecards"]',
      '["project","p1"]',
    ]);
  });

  it("on first contact refreshes only what was fetched before the stream opened", () => {
    const synced = keysOf({ type: "sync" }, 500);
    expect(synced, "data newer than the stream's opening is already current").not.toContain(
      '["project","p1","targets"]',
    );
    expect(synced, "the seven keys fetched before the stream opened").toEqual([
      '["project","p1","improvements","imp_1"]',
      '["project","p1","improvements"]',
      '["project","p1","personas","pers_1"]',
      '["project","p1","personas"]',
      '["project","p1","score-runs","run_1"]',
      '["project","p1","score-runs"]',
      '["project","p1"]',
    ]);
  });
});

describe("retryDelay", () => {
  it("reconnects quickly after a normal close and backs off with jitter after errors", () => {
    for (let i = 0; i < 50; i++) {
      expect(retryDelay(0), "a planned close reconnects within a second").toBeLessThanOrEqual(1000);
      const d3 = retryDelay(3);
      expect(d3, "the third failure waits at least half its 4 s cap").toBeGreaterThanOrEqual(2000);
      expect(d3, "and at most the cap").toBeLessThanOrEqual(4000);
      expect(retryDelay(20), "the back-off never exceeds 30 s").toBeLessThanOrEqual(30_000);
    }
  });
});
