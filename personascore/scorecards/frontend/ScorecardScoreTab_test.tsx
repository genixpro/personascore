// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * A scorecard's Score tab through its route (`/p/:project/scorecards/:card?tab=score`): the form from its prefilled
 * address and priced grading tiers, to landing on the new run graded with this card, or
 * showing why it could not start; an earlier or archived revision offering no form; and the card's runs still in
 * progress. The API is a fake that records what was sent (api_testing.ts).
 */
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { failure, fakeApi, json, type ApiCall } from "@/general/frontend/backend_api/api_testing";
import { keys } from "@/general/frontend/backend_api/client";
import type { ProjectOut } from "@/general/frontend/backend_api/types";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { newQueryClient } from "@/general/frontend/ui/testing";
import { cardDetail, job, scoreRun } from "./scorecards_testing";
import { scorecardsScreens } from "./screens";

const PROJECT = "GET /api/projects/proj_1";
const CARD = "GET /api/projects/proj_1/scorecards/card_1";
const HISTORY = "GET /api/projects/proj_1/score-runs?scorecard_id=scl_1";
const START = "POST /api/projects/proj_1/score-runs";
const RUNS = "/api/projects/proj_1/score-runs";
const QUOTE = "POST /api/projects/proj_1/billing/quote";
const path = "/p/proj_1/scorecards/card_1?tab=score";

/** The project the card belongs to. Built here: the workspace's sample data belongs to a module this one may not import. */
function project(url: string | null = "https://acme.example"): ProjectOut {
  return {
    id: "proj_1",
    workspace_id: "workspace_1",
    name: "Acme Analytics",
    product: { url, description: "", category: "", alternatives: [] },
    created_by: "u1",
    created_at: "2026-03-05T10:00:00Z",
  };
}

/** A server holding `proj_1` and its current card `card_1` with no runs yet, pricing a run at six affordable scores. */
function fakeServer(routes: Record<string, (call: ApiCall) => Response> = {}) {
  return fakeApi({
    "GET /api/projects/proj_1/judges": () =>
      json({
        judges: [
          { id: "standard", name: "Standard", credits_per_scorecard: "1" },
          { id: "judge_quick", name: "Quick", credits_per_scorecard: "0.375" },
        ],
      }),
    [PROJECT]: () => json(project()),
    [CARD]: () => json(cardDetail()),
    [HISTORY]: () => json([]),
    [QUOTE]: () =>
      json({
        id: "quote_1",
        maximum_credits: "6",
        standard_credits: "6",
        premium_credits: "18",
        shortfall_credits: "0",
        workspace_id: "workspace_1",
      }),
    ...routes,
  });
}

/** Start the priced run in one click, as a founder starting a run does. */
async function scorePage(user: { click: (e: Element) => Promise<void> }) {
  const start = await screen.findByRole("button", { name: "Start scoring" });
  await waitFor(() => expect(start.hasAttribute("disabled")).toBe(false));
  await user.click(start);
}

/** The form's address field. */
const addressField = () => screen.findByRole<HTMLInputElement>("textbox", { name: "Page address" });

describe("ScorecardScoreTab", () => {
  it("starts the address as the project's website, or as the page it was sent", async () => {
    fakeServer();
    // Isolate the address precedence from the timing of the project and rubric queries.
    const queryClient = newQueryClient();
    queryClient.setQueryData(keys.project("proj_1"), project());
    const first = await renderScreens(scorecardsScreens, path, { queryClient });
    expect((await addressField()).value).toBe("https://acme.example");
    first.unmount();
    await renderScreens(scorecardsScreens, path + "&url=https%3A%2F%2Facme.example%2Fpricing", { queryClient });
    expect((await addressField()).value, "a page sent in the address wins").toBe("https://acme.example/pricing");
  });

  it("prices and starts a run graded with this card, then opens it, keeping its improvement", async () => {
    const api = fakeServer({
      [START]: () =>
        json(
          scoreRun({ id: "run_9", job: job({ state: "queued", done: 0, total: 3 }), evaluation_summaries: [] }),
          201,
        ),
    });
    const { user, address } = await renderScreens(scorecardsScreens, path + "&improvement=imp_1");
    const field = await addressField();
    await waitFor(() => expect(field.value, "the website has loaded into the field").not.toBe(""));
    expect(screen.queryByRole("button", { name: /Scorecard$/ }), "the card is this one: no choice").toBeNull();
    await user.clear(field);
    await user.type(field, " https://acme.example/pricing ");
    await scorePage(user);

    await waitFor(() => expect(address(), "the new run opened").toBe("/p/proj_1/scores/run_9?improvement=imp_1"));
    expect(api.sent("POST", "/api/projects/proj_1/billing/quote").at(-1)?.body, "the price is for this card").toEqual({
      pricing_target: { kind: "score_run", scoring_input: { kind: "web", url: "https://acme.example/pricing" } },
      judge_id: "standard",
      scorecard_revision_ids: ["card_1"],
    });
    expect(
      api.sent("POST", RUNS).map((c) => c.body),
      "exactly one run was asked for, of the trimmed address, with this card",
    ).toEqual([
      {
        scoring_input: { kind: "web", url: "https://acme.example/pricing" },
        scorecard_revision_ids: ["card_1"],
        judge_id: "standard",
        quote_id: "quote_1",
      },
    ]);
    expect(await screen.findByRole("progressbar"), "the run opened on its progress").toBeTruthy();
    expect(api.sent("GET", `${RUNS}/run_9`), "drawn from the create response").toHaveLength(0);
  });

  it("shows saved Judges and their per-card prices before starting a run", async () => {
    const server = fakeServer();
    const { user } = await renderScreens(scorecardsScreens, path);
    await user.click(await screen.findByRole("button", { name: /Standard · 1 credit per card/ }));
    expect(await screen.findByRole("option", { name: /Quick · 0.375 credits per card/ })).toBeTruthy();
    expect(server.sent("POST", RUNS)).toHaveLength(0);
  });

  it("starts a run with the quote issued for the selected Judge", async () => {
    const server = fakeServer({
      [QUOTE]: ({ body }) => {
        const premium = (body as { judge_id: string }).judge_id === "judge_quick";
        return json({
          id: premium ? "quote_premium" : "quote_standard",
          maximum_credits: premium ? "18" : "6",
          standard_credits: "6",
          premium_credits: "18",
          shortfall_credits: "0",
          workspace_id: "workspace_1",
        });
      },
      [START]: () => json(scoreRun()),
    });
    const { user } = await renderScreens(scorecardsScreens, path);
    await user.click(await screen.findByRole("button", { name: /Standard · 1 credit per card/ }));
    await user.click(await screen.findByRole("option", { name: /Quick · 0.375 credits per card/ }));
    await scorePage(user);
    expect(server.sent("POST", RUNS)[0]?.body).toMatchObject({ judge_id: "judge_quick", quote_id: "quote_premium" });
  });

  it("recovers pricing after a temporary failure without starting a run", async () => {
    let available = false;
    const server = fakeServer({
      [QUOTE]: () =>
        available
          ? json({
              id: "quote_1",
              maximum_credits: "2",
              standard_credits: "2",
              premium_credits: "6",
              shortfall_credits: "0",
              workspace_id: "workspace_1",
            })
          : failure(503, "Pricing unavailable."),
    });
    const { user } = await renderScreens(scorecardsScreens, path);
    const retry = await screen.findByRole("button", { name: "Retry pricing" });
    available = true;
    await user.click(retry);
    expect(await screen.findByText(/2 credits maximum/)).toBeTruthy();
    expect(server.sent("POST", RUNS)).toHaveLength(0);
  });

  it("offers a cart for the missing scores and preserves the scoring destination", async () => {
    fakeServer({
      [QUOTE]: () =>
        json({
          id: "quote_1",
          workspace_id: "workspace_1",
          maximum_credits: "6",
          standard_credits: "6",
          premium_credits: "18",
          shortfall_credits: "3",
        }),
    });
    await renderScreens(scorecardsScreens, path + "&improvement=imp_1&url=https%3A%2F%2Facme.example");
    const link = await screen.findByRole("link", { name: "Buy credits" });
    const cart = new URL(link.getAttribute("href")!, "https://app.example");
    expect(cart.pathname).toBe("/w/workspace_1/billing");
    expect(cart.searchParams.get("cart")).toBe("credits");
    expect(cart.searchParams.get("return")).toContain("improvement=imp_1");
    expect(screen.getByText("You need 3 more credits to start.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Start scoring" })).toBeNull();
  });

  it("uses the project website when the prefilled address is cleared", async () => {
    const api = fakeServer({
      [PROJECT]: () => json(project()),
      [START]: () => json(scoreRun({ id: "run_9", job: job({ state: "queued" }), evaluation_summaries: [] }), 201),
    });
    const { user, address } = await renderScreens(scorecardsScreens, path);
    const field = await addressField();
    await waitFor(() => expect(field.value).toBe("https://acme.example"));
    await user.clear(field);
    await scorePage(user);
    await waitFor(() => expect(address()).toBe("/p/proj_1/scores/run_9"));
    expect(
      api.sent("POST", RUNS).map((c) => c.body),
      "the project default is sent as null",
    ).toEqual([
      {
        scoring_input: { kind: "web", url: null },
        scorecard_revision_ids: ["card_1"],
        judge_id: "standard",
        quote_id: "quote_1",
      },
    ]);
  });

  it("preserves the project website fallback through checkout when a linked page is cleared", async () => {
    fakeServer({
      [QUOTE]: () =>
        json({
          id: "quote_1",
          workspace_id: "workspace_1",
          maximum_credits: "6",
          standard_credits: "6",
          premium_credits: "18",
          shortfall_credits: "3",
        }),
    });
    const { user } = await renderScreens(scorecardsScreens, path + "&url=https%3A%2F%2Facme.example%2Fpricing");
    await screen.findByRole("link", { name: "Buy credits" });
    await user.clear(await addressField());
    const href = (await screen.findByRole("link", { name: "Buy credits" })).getAttribute("href")!;
    const cart = new URL(href, "https://app.example");
    expect(cart.searchParams.get("return")).toBe(path + "&judge=standard");
  });

  it("shows the server's reason when a run cannot start, and stays on the tab", async () => {
    fakeServer({ [START]: () => failure(409, "A scoring run is already under way for this project.") });
    const { user, address } = await renderScreens(scorecardsScreens, path);
    await scorePage(user);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("A scoring run is already under way for this project.");
    expect(within(alert).queryByRole("link"), "a reason that is not about personas offers no link").toBeNull();
    expect(address()).toBe(path);
  });

  it("offers the current card instead of a form on an earlier revision", async () => {
    fakeServer({ [CARD]: () => json(cardDetail({ current_revision_id: "card_2" })) });
    await renderScreens(scorecardsScreens, path);
    expect(await screen.findByText("This is an earlier revision")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Start scoring" })).toBeNull();
    const links = screen.getAllByRole("link", { name: "Open current scorecard" });
    expect(links.map((l) => l.getAttribute("href"))).toContain("/p/proj_1/scorecards/card_2");
  });

  it("offers no form for an archived card", async () => {
    fakeServer({ [CARD]: () => json(cardDetail({ archived: true })) });
    await renderScreens(scorecardsScreens, path);
    expect(await screen.findByText("This scorecard is archived")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Start scoring" })).toBeNull();
  });

  it("keeps the form when the card's runs cannot be loaded, and says why", async () => {
    fakeServer({ [HISTORY]: () => failure(500, "The database is unavailable.") });
    await renderScreens(scorecardsScreens, path);
    expect((await screen.findByRole("alert")).textContent).toContain("The database is unavailable.");
    expect(screen.getByRole("button", { name: "Start scoring" }), "scoring is still offered").toBeTruthy();
  });

  it("lists this card's runs still in progress beneath the form", async () => {
    fakeServer({
      [HISTORY]: () =>
        json([
          scoreRun({
            id: "run_2",
            scoring_input: { kind: "web", url: "https://acme.example/new", viewport: "desktop" },
            job: job({ state: "running" }),
            evaluation_summaries: [],
          }),
          scoreRun({ id: "run_1" }),
        ]),
    });
    await renderScreens(scorecardsScreens, path);
    const table = await screen.findByRole("grid", { name: "Scoring runs" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows, "only the unfinished run").toHaveLength(1);
    expect(within(rows[0]).getByText("https://acme.example/new")).toBeTruthy();
  });
});

it("retries the scorecard's run history when its first request fails", async () => {
  const history = `GET ${RUNS}?scorecard_id=scl_1`;
  let attempts = 0;
  fakeServer({ [history]: () => (++attempts === 1 ? failure(500, "History is unavailable.") : json([])) });
  const { user } = await renderScreens(scorecardsScreens, path);
  await screen.findByText("History is unavailable.");
  await user.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(screen.queryByText("History is unavailable.")).toBeNull());
});

it("waits for a prepared document before enabling a document score", async () => {
  fakeServer();
  const { user } = await renderScreens(scorecardsScreens, path);
  await user.click(await screen.findByText("Document", { exact: true }));
  expect(await screen.findByLabelText("Choose a document")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Start scoring" }).hasAttribute("disabled")).toBe(true);
  expect(screen.queryByRole("textbox", { name: "Page address" })).toBeNull();
});

it.each(["source=document", "document=doc_1234567890abcdef"])(
  "opens the web scoring form for %s when document scoring is unavailable",
  async (documentQuery) => {
    const server = fakeServer();
    const queryClient = newQueryClient();
    queryClient.setQueryData(keys.config, { document_scoring: false });

    await renderScreens(scorecardsScreens, `${path}&${documentQuery}`, { queryClient });

    const field = await addressField();
    await waitFor(() => expect(field.value).toBe("https://acme.example"));
    expect(screen.queryByLabelText("Choose a document")).toBeNull();
    await waitFor(() =>
      expect(server.sent("POST", "/api/projects/proj_1/billing/quote").at(-1)?.body).toMatchObject({
        pricing_target: { kind: "score_run", scoring_input: { kind: "web", url: "https://acme.example" } },
      }),
    );
  },
);

it("restores a ready document after checkout, previews its cover, and submits its immutable version", async () => {
  const id = "doc_1234567890abcdef";
  const server = fakeServer({
    [`GET /api/projects/proj_1/documents/${id}`]: () =>
      json({
        document_id: id,
        evidence_id: "evd_1234567890abcdef",
        filename: "Pricing v2.docx",
        page_count: 3,
        state: "ready",
        detail: null,
      }),
    [`GET /api/projects/proj_1/documents/${id}/cover`]: () =>
      new Response(new Uint8Array([1]), { headers: { "content-type": "image/webp" } }),
    [START]: () =>
      json(
        scoreRun({
          id: "run_doc",
          scoring_input: { kind: "document", document_id: id, filename: "Pricing v2.docx" },
          job: job({ state: "queued" }),
        }),
        201,
      ),
  });
  const { user } = await renderScreens(scorecardsScreens, path + "&document=" + id);
  expect(await screen.findByText("3 pages ready")).toBeTruthy();
  expect(screen.getByText("Pricing v2.docx")).toBeTruthy();
  await scorePage(user);
  expect(server.sent("POST", RUNS).at(-1)?.body).toEqual({
    scoring_input: { kind: "document", document_id: id },
    judge_id: "standard",
    scorecard_revision_ids: ["card_1"],
    quote_id: "quote_1",
  });
});
