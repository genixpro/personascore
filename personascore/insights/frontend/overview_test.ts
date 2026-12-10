// @module-tag unit
/**
 * What the project overview makes of a project's records (docs/design/project-overview.md): the path to a first
 * score, the fixed order of what is next, and the three groupings of the latest scores.
 */
import { describe, expect, it } from "vitest";
import { improvement, revised } from "@/improvements/frontend/improvements_testing";
import { persona } from "@/personas/frontend/personas_testing";
import { cardListing, job, runCard, scoreRun } from "@/scorecards/frontend/scorecards_testing";
import { overviewOf, type Records } from "./overview";

const NONE: Records = {
  personas: [],
  scorecards: [],
  runs: [],
  improvements: [],
};

/** An open You revise improvement of the pricing page, started from `run_1`. */
const loop = revised;

/** A finished run of `card_1` on the pricing page with one score; `at` orders it among the others. */
function scored(id: string, at: string, score: number, spread = 3, url = "https://acme.example/pricing") {
  return scoreRun({
    id,
    scoring_input: { kind: "web", url, viewport: "desktop" },
    created_at: at,
    evaluation_summaries: [runCard({ score, low: score - spread, high: score + spread })],
  });
}

const kinds = (records: Partial<Records>) => overviewOf({ ...NONE, ...records }).next.map((item) => item.kind);

describe("the path to a first score", () => {
  const stepsOf = (records: Partial<Records>) => {
    const { steps, nextStep } = overviewOf({ ...NONE, ...records });
    return {
      done: steps.filter((step) => step.done).map((step) => step.id),
      nextStep,
    };
  };

  it("starts an empty project at adding a persona", () => {
    const overview = overviewOf(NONE);
    expect(overview.scored, "nothing is scored").toBe(false);
    expect(overview.steps.map((step) => step.id)).toEqual(["persona", "research", "scorecard", "score"]);
    expect(stepsOf({})).toEqual({ done: [], nextStep: "persona" });
  });

  it("marks each step done by what the project holds", () => {
    expect(stepsOf({ personas: [persona()] }), "a persona, not yet researched").toEqual({
      done: ["persona"],
      nextStep: "research",
    });
    expect(
      stepsOf({
        personas: [persona({ researched_at: "2026-03-06T11:00:00Z" })],
      }),
    ).toEqual({
      done: ["persona", "research"],
      nextStep: "scorecard",
    });
  });

  it("asks a project with a scorecard to score a page, whatever the earlier steps say", () => {
    expect(stepsOf({ scorecards: [cardListing()] })).toEqual({
      done: ["scorecard"],
      nextStep: "score",
    });
    expect(stepsOf({ scorecards: [cardListing({ archived: true })] }).nextStep, "an archived card is not one").toBe(
      "persona",
    );
  });

  it("ends at the first finished score, not at a run that failed or is still working", () => {
    const failed = scoreRun({
      job: job({ state: "failed" }),
      evaluation_summaries: [runCard({ score: null })],
    });
    const running = scoreRun({
      id: "run_2",
      job: job({ state: "running" }),
      evaluation_summaries: [runCard({ score: null })],
    });
    const working = overviewOf({
      ...NONE,
      scorecards: [cardListing()],
      runs: [failed, running],
    });
    expect(working.scored).toBe(false);
    expect(working.active?.id, "the run in progress is offered to watch").toBe("run_2");
    expect(overviewOf({ ...NONE, runs: [scoreRun()] }).scored).toBe(true);
  });
});

describe("what is next", () => {
  const baseline = scored("run_1", "2026-03-07T09:00:00Z", 62);
  const revision = scored("run_2", "2026-03-09T09:00:00Z", 84);

  it("puts work in progress first, then decisions, then the rest in the design's order", () => {
    const records: Records = {
      personas: [
        persona({ id: "per_new", name: "Buyer" }),
        persona({
          id: "per_lone",
          name: "Finance lead",
          researched_at: "2026-03-06T11:00:00Z",
        }),
      ],
      scorecards: [
        cardListing(),
        cardListing({
          scorecard_revision_id: "card_2",
          scorecard_id: "scl_2",
          name: "Home page",
        }),
      ],
      runs: [
        scoreRun({
          id: "run_live",
          scoring_input: {
            kind: "web",
            url: "https://acme.example/live",
            viewport: "desktop",
          },
          job: job({ state: "running" }),
        }),
        scoreRun({
          id: "run_bad",
          scoring_input: {
            kind: "web",
            url: "https://acme.example/broken",
            viewport: "desktop",
          },
          created_at: "2026-03-10T09:00:00Z",
          job: job({ state: "failed", error: "The page did not load." }),
          evaluation_summaries: [runCard({ score: null })],
        }),
        revision,
        baseline,
        scoreRun({
          id: "run_home",
          scoring_input: {
            kind: "web",
            url: "https://acme.example",
            viewport: "desktop",
          },
          created_at: "2026-03-08T09:00:00Z",
          scorecard_revision_ids: ["card_2"],
          evaluation_summaries: [
            runCard({
              scorecard_revision_id: "card_2",
              scorecard_id: "scl_2",
              name: "Home page",
              score: 55,
              low: 50,
              high: 60,
            }),
          ],
        }),
      ],
      improvements: [
        loop(),
        loop({
          id: "imp_3",
          starting_version_id: "run_home",
          name: "Sharper headline",
        }),
        improvement(),
      ],
    };
    expect(overviewOf(records).next.map((item) => item.kind)).toEqual([
      "scoring",
      "writing",
      "decide",
      "rescore",
      "failed",
      "research",
      "scorecard",
    ]);
  });

  it("asks for the decision once the improvement's page has a later score, and for that score before", () => {
    const waiting = overviewOf({
      ...NONE,
      runs: [baseline],
      improvements: [loop()],
    }).next[0];
    expect(waiting.kind).toBe("rescore");
    const decide = overviewOf({
      ...NONE,
      runs: [revision, baseline],
      improvements: [loop()],
    }).next[0];
    expect(decide.kind).toBe("decide");
    if (decide.kind !== "decide") throw new Error("expected a decision");
    expect([decide.starting.id, decide.latest.id], "the latest later score is the new version").toEqual([
      "run_1",
      "run_2",
    ]);
  });

  it("does not count another page, a decided improvement or an earlier run as a new version", () => {
    const elsewhere = scored("run_other", "2026-03-09T09:00:00Z", 90, 3, "https://acme.example/about");
    expect(kinds({ runs: [elsewhere, baseline], improvements: [loop()] })[0], "another page's score").toBe("rescore");
    const decided = loop({ decision: { version_id: "run_2", note: "keep" } });
    expect(
      kinds({ runs: [revision, baseline], improvements: [decided] }),
      "a decided improvement asks nothing",
    ).not.toContain("decide");
  });

  it("offers the lowest latest score below 90, unless an open improvement already starts from it", () => {
    const scorecards = [
      cardListing(),
      cardListing({
        scorecard_revision_id: "card_2",
        scorecard_id: "scl_2",
        name: "Home page",
      }),
    ];
    const home = scoreRun({
      id: "run_home",
      scoring_input: {
        kind: "web",
        url: "https://acme.example",
        viewport: "desktop",
      },
      created_at: "2026-03-08T09:00:00Z",
      scorecard_revision_ids: ["card_2"],
      evaluation_summaries: [
        runCard({
          scorecard_revision_id: "card_2",
          scorecard_id: "scl_2",
          name: "Home page",
          score: 71,
          low: 68,
          high: 74,
        }),
      ],
    });
    const weakest = overviewOf({ ...NONE, scorecards, runs: [home, baseline] }).next[0];
    if (weakest.kind !== "weakest") throw new Error(`expected the weakest score, got ${weakest.kind}`);
    expect(weakest.tile.scorecard.name, "62 is lower than 71").toBe("Pricing page");
    expect(
      kinds({ scorecards, runs: [home, baseline], improvements: [loop()] }),
      "the improvement covers the pricing page",
    ).toEqual(["rescore", "weakest"]);
    const next = overviewOf({
      ...NONE,
      scorecards,
      runs: [home, baseline],
      improvements: [loop()],
    }).next[1];
    expect(next.kind === "weakest" && next.tile.scorecard.name, "so the next lowest is offered").toBe("Home page");
    const strong = scored("run_1", "2026-03-07T09:00:00Z", 93);
    expect(kinds({ scorecards: [cardListing()], runs: [strong] }), "a 93 needs no work").toEqual([]);
  });

  it("offers a failed page only while the failure is that page's latest run", () => {
    const failed = scoreRun({
      id: "run_bad",
      scoring_input: {
        kind: "web",
        url: "https://acme.example/pricing",
        viewport: "desktop",
      },
      created_at: "2026-03-06T09:00:00Z",
      job: job({ state: "failed" }),
      evaluation_summaries: [runCard({ score: null })],
    });
    expect(kinds({ runs: [baseline, failed] }), "scored since").not.toContain("failed");
    expect(
      kinds({
        runs: [{ ...failed, created_at: "2026-03-08T09:00:00Z" }, baseline],
      }),
    ).toContain("failed");
  });
});

describe("the latest results", () => {
  const scorecards = [
    cardListing({
      source_personas: [
        {
          persona_id: "per_1",
          persona_ref: null,
          name: "Head of Product",
          color: null,
          character: null,
        },
      ],
    }),
    cardListing({
      scorecard_revision_id: "card_2",
      scorecard_id: "scl_2",
      name: "Home page",
    }),
  ];
  const runs = [
    scored("run_3", "2026-03-09T09:00:00Z", 84),
    scored("run_2", "2026-03-08T09:00:00Z", 70, 3, "https://acme.example/about"),
    scored("run_1", "2026-03-07T09:00:00Z", 62),
  ];
  const overview = overviewOf({
    ...NONE,
    personas: [persona({ id: "per_1" }), persona({ id: "per_2", name: "Buyer" })],
    scorecards,
    runs,
  });

  it("gives each active scorecard its latest score and the one before it on the same page", () => {
    const [pricing, home] = overview.scores;
    expect([pricing.latest?.run.id, pricing.previous?.run.id], "run_2 graded another page").toEqual(["run_3", "run_1"]);
    expect(home.latest, "never scored").toBeNull();
    const archived = overviewOf({
      ...NONE,
      scorecards: [cardListing({ archived: true })],
      runs,
    });
    expect(archived.scores, "an archived card has no tile").toEqual([]);
  });

  it("follows a scorecard across its revisions by its scorecard ID", () => {
    const edited = scoreRun({
      id: "run_4",
      scoring_input: {
        kind: "web",
        url: "https://acme.example/pricing",
        viewport: "desktop",
      },
      created_at: "2026-03-10T09:00:00Z",
      scorecard_revision_ids: ["card_1b"],
      evaluation_summaries: [
        runCard({
          scorecard_revision_id: "card_1b",
          revision_number: 2,
          score: 88,
          low: 85,
          high: 91,
        }),
      ],
    });
    const tile = overviewOf({ ...NONE, scorecards, runs: [edited, ...runs] }).scores[0];
    expect(tile.latest?.run.id).toBe("run_4");
  });

  it("groups scorecards under the personas they were built from", () => {
    const [head, buyer] = overview.personas;
    expect(head.scores.map((tile) => tile.scorecard.name)).toEqual(["Pricing page"]);
    expect(head.weakest?.latest?.score).toBe(84);
    expect([buyer.scores, buyer.weakest], "a persona no scorecard was built from").toEqual([[], null]);
  });

  it("groups scores by page, newest page first, each card with its change on that page", () => {
    expect(overview.pages.map((page) => page.name)).toEqual(["acme.example/pricing", "acme.example/about"]);
    const [pricing] = overview.pages;
    expect([pricing.scores[0].latest.score, pricing.scores[0].previous?.score]).toEqual([84, 62]);
    expect(pricing.run.id, "the page's newest run").toBe("run_3");
  });

  it("names a document by its file, and keeps two uploads of one file name apart", () => {
    const upload = (id: string, document: string) =>
      scoreRun({
        id,
        scoring_input: {
          kind: "document",
          document_id: document,
          filename: "deck.pdf",
        },
      });
    const pages = overviewOf({
      ...NONE,
      runs: [upload("run_a", "doc_1"), upload("run_b", "doc_2")],
    }).pages;
    expect(pages.map((page) => [page.name, page.document])).toEqual([
      ["deck.pdf", true],
      ["deck.pdf", true],
    ]);
  });
});
