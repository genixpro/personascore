// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The project overview through its route (`/p/:project`), against docs/design/project-overview.md: the path to a
 * first score, what is next once there is one, the three lenses on the latest results, and what the page says
 * when the project or its lists cannot be read. The API is a fake (api_testing.ts); the project's event stream is
 * left unanswered, as while a connection is being made.
 */
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import type { ImprovementLoopOut, ProjectOut } from "@/general/frontend/backend_api/types";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { optimization } from "@/optimizer/frontend/optimizer_testing";
import { persona } from "@/personas/frontend/personas_testing";
import {
  cardListing,
  criterion,
  evaluation,
  job,
  runCard,
  scoreRun,
  scoreRunDetail,
} from "@/scorecards/frontend/scorecards_testing";
import { project } from "@/workspace/frontend/workspace_testing";
import type { Records } from "./overview";
import { insightsScreens } from "./screens";

const BASE = "GET /api/projects/proj_1";

afterEach(() => localStorage.clear());

/** A server holding `proj_1` with the given lists; a list left out is empty. */
function fakeProject(records: Partial<Records> = {}, product?: ProjectOut["product"]) {
  return fakeApi({
    [BASE]: () => json(project(product ? { product } : {})),
    [`${BASE}/personas`]: () => json(records.personas ?? []),
    [`${BASE}/scorecards`]: () => json(records.scorecards ?? []),
    [`${BASE}/score-runs`]: () => json(records.runs ?? []),
    [`${BASE}/improvement-loops`]: () => json(records.loops ?? []),
    [`${BASE}/content-optimizations`]: () => json(records.optimizations ?? []),
    [`${BASE}/score-runs/run_2`]: () =>
      json(
        scoreRunDetail({
          id: "run_2",
          evaluations: [
            evaluation({
              criterion_results: [
                criterion(),
                criterion({
                  criterion_id: "next_step",
                  criterion_title: "Is the next step proportionate to a first visit?",
                  score: 40,
                  improvement: "Offer a way to see the product working without a call.",
                }),
              ],
            }),
          ],
        }),
      ),
  });
}

const renderOverview = () => renderScreens(insightsScreens, "/p/proj_1");

const PRICING = "https://acme.example/pricing";
const baseline = scoreRun({
  id: "run_1",
  scoring_input: { kind: "web", url: PRICING, viewport: "desktop" },
  created_at: "2026-03-07T09:00:00Z",
});
const revision = scoreRun({
  id: "run_2",
  scoring_input: { kind: "web", url: PRICING, viewport: "desktop" },
  created_at: "2026-03-09T09:00:00Z",
  evaluation_summaries: [runCard({ score: 84, low: 81, high: 87 })],
});
const head = persona({ id: "per_1", researched_at: "2026-03-06T11:00:00Z" });
const pricingCard = cardListing({
  authoring_source: { kind: "personas", persona_ids: ["per_1"] },
  source_personas: [
    { persona_id: "per_1", persona_ref: null, name: "Head of Product", color: "coral", character: null },
  ],
});
const loop: ImprovementLoopOut = {
  id: "loop_1",
  goal: "Make pricing clearer",
  baseline_run_id: "run_1",
  decision: null,
};

/** A project that has been scored twice on one page, with a loop open on the first score. */
const SCORED: Partial<Records> = {
  personas: [head],
  scorecards: [pricingCard],
  runs: [revision, baseline],
  loops: [loop],
};

describe("ProjectOverviewScreen", () => {
  describe("the header", () => {
    it("names the project, links its website in a new tab and shows its product description", async () => {
      fakeProject();
      await renderOverview();
      expect(await screen.findByRole("heading", { name: "Acme Analytics", level: 1 })).toBeTruthy();
      const link = screen.getByRole("link", { name: "acme.example, opens in a new tab" });
      expect(link.getAttribute("href"), "the website links to the product").toBe("https://acme.example");
      expect(link.getAttribute("target"), "in a new tab, so the app stays open").toBe("_blank");
      expect(link.getAttribute("rel"), "without telling that site where the visitor came from").toBe("noreferrer");
      const product = await screen.findByRole("region", { name: "Product" });
      expect(within(product).getByText("Dashboards for small shops."), "the description is shown in full").toBeTruthy();
      expect(document.title, "the browser tab names the project").toContain("Acme Analytics");
    });

    it("shows an address that is not a web address as text, never as a link", async () => {
      fakeProject({}, { url: "javascript:alert(1)", description: "", category: "", alternatives: [] });
      await renderOverview();
      expect(await screen.findByText("javascript:alert(1)"), "the stored value is still shown").toBeTruthy();
      expect(screen.queryByRole("link", { name: /javascript/ }), "but it cannot be followed").toBeNull();
    });

    it("leaves out a website and description the project does not have", async () => {
      fakeProject({}, { url: null, description: "", category: "", alternatives: [] });
      await renderOverview();
      await screen.findByRole("region", { name: "Get your first score" });
      expect(screen.queryByRole("region", { name: "Product" }), "nothing to say about the product").toBeNull();
      expect(screen.queryByText("Not set"), "and no placeholder that leads nowhere").toBeNull();
    });
  });

  describe("before the first score", () => {
    /** The steps as drawn: each one's name, its status word, and whether it is marked as the current step. */
    async function steps() {
      const path = await screen.findByRole("region", { name: "Get your first score" });
      return within(path)
        .getAllByRole("listitem")
        .map((li) => [
          within(li).getByRole("heading").textContent,
          li.querySelector(".status")?.textContent ?? null,
          li.getAttribute("aria-current") === "step",
        ]);
    }

    it("shows four steps with the first one next, and nothing about results", async () => {
      fakeProject();
      await renderOverview();
      expect(await steps()).toEqual([
        ["Add a persona", "Next", true],
        ["Research them", null, false],
        ["Build a scorecard", null, false],
        ["Score a page", null, false],
      ]);
      const path = screen.getByRole("region", { name: "Get your first score" });
      expect(within(path).getByText("0 of 4 done")).toBeTruthy();
      const actions = within(path).getAllByRole("link");
      expect(
        actions.map((a) => [a.textContent, a.getAttribute("href")]),
        "one action, on the next step",
      ).toEqual([["Add a persona", "/p/proj_1/personas/new"]]);
      expect(screen.getByText("Your scores will appear here"), "the empty region says what is coming").toBeTruthy();
      expect(screen.queryByRole("region", { name: "Next up" })).toBeNull();
      expect(screen.queryByRole("region", { name: "Latest results" })).toBeNull();
    });

    it("marks steps done by what the project holds and moves the action on", async () => {
      fakeProject({ personas: [persona({ id: "per_1" })] });
      await renderOverview();
      expect(await steps()).toEqual([
        ["Add a persona", "Done", false],
        ["Research them", "Next", true],
        ["Build a scorecard", null, false],
        ["Score a page", null, false],
      ]);
      const path = screen.getByRole("region", { name: "Get your first score" });
      expect(within(path).getByText("1 of 4 done")).toBeTruthy();
      const action = within(path).getByRole("link", { name: "Research Head of Product" });
      expect(action.getAttribute("href"), "research starts on the persona's own page").toBe("/p/proj_1/personas/per_1");
    });

    it("asks a project with a scorecard to score a page", async () => {
      fakeProject({ scorecards: [cardListing()] });
      await renderOverview();
      expect((await steps()).map(([name, , current]) => current && name).filter(Boolean)).toEqual(["Score a page"]);
      const path = screen.getByRole("region", { name: "Get your first score" });
      expect(within(path).getByRole("link", { name: "Score a page" }).getAttribute("href")).toBe(
        "/p/proj_1/scorecards/card_1?tab=score",
      );
    });

    it("offers to watch a first score that is being worked out", async () => {
      const running = scoreRun({ job: job({ state: "running" }), evaluation_summaries: [runCard({ score: null })] });
      fakeProject({ scorecards: [cardListing()], runs: [running] });
      await renderOverview();
      const path = await screen.findByRole("region", { name: "Get your first score" });
      const watch = await within(path).findByRole("link", { name: "Watch it score" });
      expect(watch.getAttribute("href")).toBe("/p/proj_1/scores/run_1");
    });
  });

  describe("what is next", () => {
    it("retires the steps once a score exists", async () => {
      fakeProject(SCORED);
      await renderOverview();
      await screen.findByRole("region", { name: "Next up" });
      expect(screen.queryByRole("region", { name: "Get your first score" })).toBeNull();
    });

    it("asks for a loop's decision with both scores and whether the change is beyond noise", async () => {
      fakeProject(SCORED);
      await renderOverview();
      const next = await screen.findByRole("region", { name: "Next up" });
      expect(within(next).getByRole("heading", { name: "Keep the changes to acme.example/pricing?" })).toBeTruthy();
      expect(within(next).getByText("Make pricing clearer", { exact: false })).toBeTruthy();
      const before = within(next).getByRole("group", { name: "Before" });
      const after = within(next).getByRole("group", { name: "After" });
      expect(before.textContent, "the baseline with its range").toMatch(/Score 62.*58–66/);
      expect(after.textContent, "the revision with its range").toMatch(/Score 84.*81–87/);
      expect(within(next).getByText("+22, beyond noise"), "in the revision review's words").toBeTruthy();
      const action = within(next).getByRole("link", { name: "Review the revision" });
      expect(action.getAttribute("href")).toBe("/p/proj_1/improve?loop=loop_1");
    });

    it("asks for the second score while the loop has only its baseline", async () => {
      fakeProject({ ...SCORED, runs: [baseline] });
      await renderOverview();
      const next = await screen.findByRole("region", { name: "Next up" });
      expect(within(next).getByRole("heading", { name: "Score acme.example/pricing again" })).toBeTruthy();
      expect(within(next).getByRole("link", { name: "Score the revision" }).getAttribute("href")).toBe(
        "/p/proj_1/improve?loop=loop_1",
      );
    });

    it("shows one primary action and at most three more under After that", async () => {
      const personas = [head, ...["a", "b", "c", "d"].map((n) => persona({ id: `per_${n}`, name: `Buyer ${n}` }))];
      fakeProject({ ...SCORED, personas, optimizations: [optimization()] });
      await renderOverview();
      const next = await screen.findByRole("region", { name: "Next up" });
      expect(
        within(next).getByRole("heading", { name: "Optimizing Home page hero" }),
        "work in progress leads",
      ).toBeTruthy();
      expect(within(next).getAllByRole("link")).toHaveLength(1);
      const after = screen.getByRole("region", { name: "After that" });
      expect(
        within(after)
          .getAllByRole("listitem")
          .map((li) => within(li).getByRole("link").getAttribute("href")),
        "the decision, then two of the four personas waiting for research",
      ).toEqual(["/p/proj_1/improve?loop=loop_1", "/p/proj_1/personas/per_a", "/p/proj_1/personas/per_b"]);
      expect(document.querySelectorAll(".btn-pri"), "one primary action on the page").toHaveLength(1);
    });

    it("says the project is up to date when nothing is pending, and offers to score a page", async () => {
      const strong = scoreRun({ evaluation_summaries: [runCard({ score: 93, low: 91, high: 95 })] });
      fakeProject({ personas: [head], scorecards: [pricingCard], runs: [strong] });
      await renderOverview();
      const next = await screen.findByRole("region", { name: "Next up" });
      expect(within(next).getByRole("heading", { name: "You're up to date" })).toBeTruthy();
      expect(within(next).getByRole("link", { name: "Score a page" }).getAttribute("href")).toBe(
        "/p/proj_1/scorecards",
      );
      expect(screen.queryByRole("region", { name: "After that" }), "nothing queued").toBeNull();
    });

    it("names the weakest score and links to what the scorecard said", async () => {
      fakeProject({ personas: [head], scorecards: [pricingCard], runs: [baseline] });
      await renderOverview();
      const next = await screen.findByRole("region", { name: "Next up" });
      expect(
        within(next).getByRole("heading", { name: "Pricing page scored 62 on acme.example/pricing" }),
      ).toBeTruthy();
      expect(within(next).getByRole("link", { name: "See what to fix" }).getAttribute("href")).toBe(
        "/p/proj_1/scores/run_1",
      );
    });
  });

  describe("the latest results", () => {
    const results = () => screen.findByRole("region", { name: "Latest results" });

    it("opens on Scores: each scorecard with its score, range and change", async () => {
      fakeProject({
        ...SCORED,
        scorecards: [
          pricingCard,
          cardListing({ scorecard_revision_id: "card_2", scorecard_id: "scl_2", name: "Home page" }),
        ],
      });
      await renderOverview();
      const region = await results();
      expect(within(region).getByRole("radio", { name: "Scores" }).getAttribute("aria-checked")).toBe("true");
      const [pricing, home] = within(region).getAllByRole("listitem");
      expect(within(pricing).getByRole("link", { name: "Pricing page" }).getAttribute("href")).toBe(
        "/p/proj_1/scorecards/card_1",
      );
      expect(pricing.textContent).toMatch(/Score 84.*81–87/);
      expect(within(pricing).getByText("+22, beyond noise")).toBeTruthy();
      expect(within(pricing).getByText("acme.example/pricing", { exact: false })).toBeTruthy();
      expect(within(home).getByText("Not scored yet")).toBeTruthy();
      expect(within(home).getByRole("link", { name: "Score a page with Home page" }).getAttribute("href")).toBe(
        "/p/proj_1/scorecards/card_2?tab=score",
      );
    });

    it("shows the same scores by persona, with the weakest question from the scorecard", async () => {
      fakeProject({ ...SCORED, personas: [head, persona({ id: "per_2", name: "Buyer" })] });
      const { user } = await renderOverview();
      const region = await results();
      await user.click(within(region).getByRole("radio", { name: "Personas" }));
      const [first, second] = within(region).getAllByRole("listitem");
      expect(within(first).getByRole("link", { name: "Head of Product" }).getAttribute("href")).toBe(
        "/p/proj_1/personas/per_1",
      );
      expect(first.textContent).toMatch(/Pricing page.*Score 84/);
      expect(
        await within(first).findByText("Offer a way to see the product working without a call."),
        "the lowest-scoring question's improvement, read from the run",
      ).toBeTruthy();
      expect(within(first).getByText("Is the next step proportionate to a first visit?")).toBeTruthy();
      expect(within(second).getByText("Not researched yet"), "a persona with nothing to show says why").toBeTruthy();
      expect(within(second).getByRole("link", { name: "Research Buyer" }).getAttribute("href")).toBe(
        "/p/proj_1/personas/per_2",
      );
    });

    it("shows the same scores by page, with the way to score each again", async () => {
      const failed = scoreRun({
        id: "run_bad",
        scoring_input: { kind: "web", url: "https://acme.example/broken", viewport: "desktop" },
        created_at: "2026-03-01T09:00:00Z",
        job: job({ state: "failed" }),
        evaluation_summaries: [runCard({ score: null })],
      });
      fakeProject({ ...SCORED, runs: [revision, baseline, failed] });
      const { user } = await renderOverview();
      const region = await results();
      await user.click(within(region).getByRole("radio", { name: "Pages" }));
      const [pricing, broken] = within(region).getAllByRole("listitem");
      expect(within(pricing).getByRole("link", { name: "acme.example/pricing" }).getAttribute("href")).toBe(
        "/p/proj_1/scores/run_2",
      );
      expect(pricing.textContent).toMatch(/Pricing page.*Score 84/);
      expect(within(pricing).getByText("+22, beyond noise")).toBeTruthy();
      expect(
        within(pricing).getByRole("link", { name: "Score again: acme.example/pricing" }).getAttribute("href"),
      ).toBe("/p/proj_1/scorecards/card_1?tab=score&url=https%3A%2F%2Facme.example%2Fpricing");
      expect(within(broken).getByText("Failed"), "a page whose latest run failed is marked").toBeTruthy();
    });

    it("remembers the chosen lens for the next visit", async () => {
      fakeProject(SCORED);
      const first = await renderOverview();
      await first.user.click(within(await results()).getByRole("radio", { name: "Pages" }));
      first.unmount();
      await renderOverview();
      const region = await results();
      expect(within(region).getByRole("radio", { name: "Pages" }).getAttribute("aria-checked")).toBe("true");
      expect(within(region).getByRole("link", { name: "acme.example/pricing" })).toBeTruthy();
    });
  });

  describe("reading the project", () => {
    it("follows the project's event stream", async () => {
      const api = fakeProject();
      await renderOverview();
      await screen.findByRole("heading", { name: "Acme Analytics" });
      await waitFor(() => expect(api.sent("GET", "/api/projects/proj_1/events")).toHaveLength(1));
    });

    it("says why when the project cannot be opened, and shows nothing else", async () => {
      fakeApi({ [BASE]: () => failure(404, "Project not found.") });
      await renderOverview();
      const alert = await screen.findByRole("alert");
      expect(alert.textContent).toContain("This project could not be opened");
      expect(alert.textContent).toContain("Project not found.");
      expect(screen.queryByRole("region")).toBeNull();
    });

    it("reports results that cannot be loaded once, with a retry", async () => {
      let fail = true;
      fakeApi({
        [BASE]: () => json(project()),
        [`${BASE}/personas`]: () => json([head]),
        [`${BASE}/scorecards`]: () => (fail ? failure(500, "The server is busy.") : json([pricingCard])),
        [`${BASE}/score-runs`]: () => (fail ? failure(500, "The server is busy.") : json([baseline])),
        [`${BASE}/improvement-loops`]: () => json([]),
        [`${BASE}/content-optimizations`]: () => json([]),
      });
      const { user } = await renderOverview();
      const alert = await screen.findByRole("alert");
      expect(alert.textContent).toContain("The project's results could not be loaded");
      expect(screen.getAllByRole("alert"), "two failed lists, one message").toHaveLength(1);
      fail = false;
      await user.click(within(alert).getByRole("button", { name: "Try again" }));
      expect(await screen.findByRole("region", { name: "Next up" })).toBeTruthy();
    });

    it("still shows results when loops and optimizations cannot be loaded", async () => {
      fakeApi({
        [BASE]: () => json(project()),
        [`${BASE}/personas`]: () => json([head]),
        [`${BASE}/scorecards`]: () => json([pricingCard]),
        [`${BASE}/score-runs`]: () => json([baseline]),
        [`${BASE}/improvement-loops`]: () => failure(500, "The server is busy."),
        [`${BASE}/content-optimizations`]: () => failure(500, "The server is busy."),
      });
      await renderOverview();
      expect(await screen.findByRole("region", { name: "Latest results" })).toBeTruthy();
      expect(screen.queryByRole("alert"), "Improve reports its own failures").toBeNull();
    });
  });
});
