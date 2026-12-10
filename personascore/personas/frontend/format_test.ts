// @module-tag unit
/** How buying roles, weights, a persona's research status, claims' backing and sources are worded on the personas screens. */
import { describe, expect, it } from "vitest";
import type { Backing, BuyingRole, ClaimKind, ResearchModule } from "@/general/frontend/backend_api/types";
import {
  BACKING_MARKS,
  RESEARCH_SECTIONS,
  backedClaims,
  claimKindLabel,
  claimSections,
  isBacked,
  researchStatus,
  researchSummary,
  roleLabel,
  roleWithMeaning,
  sourceAddress,
  sourceName,
  authoringWeightLabel,
} from "./format";
import { claim, persona, research, researchJob } from "./personas_testing";

describe("roles and weights", () => {
  it("names a buying role, alone and with its meaning", () => {
    expect(roleLabel("budget_owner"), "the role's own word").toBe("Budget owner");
    expect(roleWithMeaning("evaluator"), "and what the role does").toBe(
      "Evaluator · compares the options and recommends one",
    );
  });

  it("shows a role this build does not know in plain words", () => {
    expect(roleLabel("end_customer" as BuyingRole), "a newer server's role").toBe("End customer");
    expect(roleWithMeaning("end_customer" as BuyingRole), "with no meaning made up for it").toBe("End customer");
  });

  it("shows the authoring priority for a committee weight, and shows an unknown weight as its number", () => {
    expect(authoringWeightLabel(0), "zero authoring priority").toBe("0 · no priority");
    expect(authoringWeightLabel(4), "maximum authoring priority").toBe("4 · highest priority");
    expect(authoringWeightLabel(7), "a weight outside 0 to 4").toBe("7");
  });
});

describe("researchStatus", () => {
  it("says a persona with no research and no run is not researched", () => {
    expect(researchStatus(persona()), "nothing has been asked for").toEqual({
      label: "Not researched",
      tone: "neutral",
    });
  });

  it("says a persona is being researched while its newest run is queued or running", () => {
    for (const state of ["queued", "running"] as const) {
      expect(
        researchStatus(persona({ researched_at: "2026-03-08T14:00:40Z", research_job: researchJob({ state }) })).label,
        `${state}: the run under way matters more than the older research's date`,
      ).toBe("Researching…");
    }
  });

  it("gives the date of the research once its run is done", () => {
    expect(
      researchStatus(persona({ researched_at: "2026-03-08T14:00:40Z", research_job: researchJob() })),
      "a short date with the month as a word",
    ).toEqual({ label: "Researched 8 Mar 2026", tone: "holds" });
  });

  it("says the research failed when the newest run did, even if an older run's findings remain", () => {
    const failed = researchJob({ state: "failed", error: "The model could not be reached." });
    expect(researchStatus(persona({ research_job: failed })).label, "never researched, and the run failed").toBe(
      "Research failed",
    );
    expect(
      researchStatus(persona({ researched_at: "2026-03-08T14:00:40Z", research_job: failed })),
      "the newest run is the news",
    ).toEqual({ label: "Research failed", tone: "not-hold" });
  });
});

describe("claims", () => {
  it("lists every research section in the order shown, each claim section with its kind of claim", () => {
    expect(
      RESEARCH_SECTIONS.map((section) => [section.id, section.title, section.kind]),
      "each section with its heading and the kind of claim it holds; the role holds none",
    ).toEqual([
      ["role", "Role", null],
      ["pains", "Pains", "pain"],
      ["triggers", "Triggers", "trigger"],
      ["objections", "Objections", "objection"],
      ["demographics", "Demographics", "demographic"],
      ["psychographics", "Psychographics", "psychographic"],
      ["tools", "Tools & workflow", "tool"],
      ["buying", "Buying behaviour", "buying_step"],
    ]);
    expect(claimKindLabel("objection"), "one claim of a kind").toBe("Objection");
    expect(claimKindLabel("buying_step"), "one claim of a new kind").toBe("Buying step");
    expect(claimKindLabel("job_to_do" as ClaimKind), "a newer server's kind, in plain words").toBe("Job to do");
  });

  it("shows only the claim sections a research run was asked for, in the registry's order", () => {
    expect(
      claimSections(research({ researched_modules: ["buying", "role", "pains"] })).map((section) => section.id),
      "the role is not a claim section, and the order is the registry's, not the run's",
    ).toEqual(["pains", "buying"]);
    expect(
      claimSections(research({ researched_modules: ["role", "objections", "rumours" as ResearchModule] })).map(
        (s) => s.id,
      ),
      "a section a newer server added, which this build cannot show, is left out",
    ).toEqual(["objections"]);
  });

  it("gives a section's backed claims with the first-hand ones first, leaving out those without a source", () => {
    const found = research({
      claims: [
        claim({ id: "c1", statement: "cited", backing: "cited" }),
        claim({ id: "c2", statement: "guess", backing: "none", source_ids: [] }),
        claim({ id: "c3", statement: "first-hand", backing: "first_hand" }),
        claim({ id: "c4", statement: "a trigger", kind: "trigger" }),
      ],
    });
    expect(
      backedClaims(found, "pain").map((c) => c.statement),
      "first-hand before cited; the guess and the other kind are not among them",
    ).toEqual(["first-hand", "cited"]);
  });

  it("counts a claim as backed only when its sources are first-hand or cited", () => {
    expect(
      (["first_hand", "cited", "none", "rumoured"] as Backing[]).map((b) => isBacked(b)),
      "no source, and a backing this build does not know, are both unbacked",
    ).toEqual([true, true, false, false]);
  });

  it("marks first-hand and cited claims with different words, not only different tones", () => {
    expect(BACKING_MARKS.first_hand.label, "people speaking for themselves").toBe("First-hand");
    expect(BACKING_MARKS.cited.label, "everything else that has a source").toBe("Other sources");
    expect(BACKING_MARKS.first_hand.label, "the two labels differ").not.toBe(BACKING_MARKS.cited.label);
  });
});

describe("researchSummary", () => {
  it("says how many claims have a source and how many pages they rest on, leaving the guesses out of the count", () => {
    // The time of day depends on the reader's time zone, so only the parts that do not are compared.
    const summary = researchSummary(research());
    expect(summary, "the sample holds four claims, one of them without a source").toMatch(
      /^Researched \d+ Mar 2026, \d\d:\d\d · 3 findings from 3 sources$/,
    );
    expect(
      researchSummary(research({ claims: [claim()], sources: [] })),
      "one of each is not given a plural",
    ).toContain("1 finding from 0 sources");
    const figure = {
      source_ids: ["src_1"],
      data: {
        dimension: "work_style" as const,
        trait: "Attention to Detail",
        kind: "rating" as const,
        value: 92,
        scale: { low: 0, high: 100 },
        population: "Accountants",
        geography: "United States",
        year: 2025,
        coverage: "target" as const,
      },
    };
    expect(
      researchSummary(research({ claims: [claim()], psychographics: [figure] })),
      "a verified psychographic figure is a finding too",
    ).toContain("2 findings");
  });
});

describe("sources", () => {
  it("names a source by its site, read from its address when the API gave no site", () => {
    expect(sourceName({ domain: "reddit.com", url: null }), "the site as sent").toBe("reddit.com");
    expect(sourceName({ domain: "", url: "https://www.g2.com/products/x/reviews" }), "the address's host").toBe(
      "g2.com",
    );
    expect(sourceName({ domain: "", url: null }), "neither is known").toBe("Unknown site");
    expect(sourceName({ domain: "", url: "not an address" }), "an address that cannot be read").toBe("Unknown site");
  });

  it("shows a page's address without its scheme", () => {
    expect(sourceAddress("https://www.reddit.com/r/SaaS/comments/1/x?sort=top"), "host, path and query").toBe(
      "www.reddit.com/r/SaaS/comments/1/x?sort=top",
    );
    expect(sourceAddress("https://g2.com/"), "a front page drops its lone slash").toBe("g2.com");
    expect(sourceAddress("not an address"), "an address that cannot be parsed is shown as it is").toBe(
      "not an address",
    );
  });
});
