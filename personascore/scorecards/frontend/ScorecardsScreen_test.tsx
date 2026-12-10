// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * Scoring's landing page through its route (`/p/:project/scorecards`): the project's scorecards as a grid or a list,
 * with a direct way to open each card; a new scorecard from the dashed item that leads them and when there are none;
 * and a page and improvement sent here riding along to the chosen card. Runs are not listed here. Also the
 * old `/scores` address, which redirects here. The API is a fake (api_testing.ts).
 */
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { failure, fakeApi, json, type ApiCall } from "@/general/frontend/backend_api/api_testing";
import { keys } from "@/general/frontend/backend_api/client";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { AVATAR, cardListing, job, runCard, scoreRun } from "./scorecards_testing";
import { scorecardsScreens } from "./screens";

const path = "/p/proj_1/scorecards";
const CARDS = "GET /api/projects/proj_1/scorecards";
const RUNS = "GET /api/projects/proj_1/score-runs";

/** Two cards: the panel's pricing card and a buying committee's, judged by two named personas. */
const twoCards = () => [
  cardListing({ description: "How a first-time visitor reads the pricing page." }),
  cardListing({
    scorecard_revision_id: "card_2",
    scorecard_id: "scl_2",
    name: "Buying committee",
    authoring_source: { kind: "personas", persona_ids: ["per_1", "per_2"] },
    source_personas: [
      { persona_ref: null, persona_id: "per_1", name: "Founder", color: "coral", character: null },
      { persona_ref: null, persona_id: "per_2", name: "Finance lead", color: "teal", character: null },
    ],
    revision_number: 2,
    criteria_count: 1,
  }),
];

/** A server for `proj_1` with these cards and no runs, plus the routes a test is about. */
function fakeServer(routes: Record<string, (call: ApiCall) => Response> = {}) {
  return fakeApi({
    "GET /api/projects/proj_1": () =>
      json({
        id: "proj_1",
        workspace_id: "workspace_1",
        name: "Acme Analytics",
        product: { url: "https://acme.example", description: "", category: "", alternatives: [] },
        created_by: "u1",
        created_at: "2026-03-05T10:00:00Z",
      }),
    [CARDS]: () => json(twoCards()),
    [RUNS]: () => json([]),
    ...routes,
  });
}

afterEach(() => localStorage.clear());

describe("ScorecardsScreen", () => {
  it("opens Scoring on a grid where the full card is the only link", async () => {
    fakeServer();
    await renderScreens(scorecardsScreens, path);
    expect(await screen.findByRole("heading", { level: 1, name: "Scoring" })).toBeTruthy();
    const grid = await screen.findByRole("list", { name: "Scorecards" });
    expect(grid.dataset.view, "the grid is the default view").toBe("grid");
    expect(screen.getByRole("radio", { name: "Grid" }).getAttribute("aria-checked")).toBe("true");
    const card = within(grid).getByRole("link", { name: "Buying committee" });
    expect(card.getAttribute("href")).toBe(path + "/card_2");
    expect(within(card).getByRole("heading", { name: "Buying committee" })).toBeTruthy();
    expect(card.querySelector(".scorecard-avatar"), "the artwork sits inside the card link").toBeTruthy();
    expect(within(grid).getAllByRole("link"), "the add item, then a single destination per card").toHaveLength(3);
    expect(within(grid).queryByText("How a first-time visitor reads the pricing page.")).toBeNull();
    expect(within(grid).queryByText("1 criterion · revision 2")).toBeNull();
    expect(within(grid).queryByText("Finance lead")).toBeNull();
    await waitFor(() =>
      expect(document.title, "the browser tab names the screen and the project").toBe(
        "Scoring · Acme Analytics · Persona Score",
      ),
    );
  });

  it("shows a compact score in Grid and an annotated run link in List", async () => {
    const scored = cardListing({
      last_score: { run_id: "run_7", score: 71.6, low: 66, high: 75.2, scored_at: "2026-03-09T10:00:00Z" },
    });
    fakeServer({ [CARDS]: () => json([scored, twoCards()[1]]) });
    const { user } = await renderScreens(scorecardsScreens, path);
    const grid = await screen.findByRole("list", { name: "Scorecards" });
    const pricing = within(grid).getByRole("link", { name: "Pricing page", description: "Last score 72 out of 100" });
    expect(within(pricing).getByText("72")).toBeTruthy();
    expect(pricing.querySelector('[data-measure="score"]')).toBeTruthy();
    const committee = within(grid).getByRole("link", { name: "Buying committee", description: "Not scored yet" });
    expect(within(committee).getAllByText("Not scored yet")[0]).toBeTruthy();

    await user.click(screen.getByRole("radio", { name: "List" }));
    const list = await screen.findByRole("list", { name: "Scorecards" });
    expect(list.dataset.view).toBe("list");
    const [, first, second] = within(list).getAllByRole("listitem");
    const link = within(first).getByRole("link", { name: "Last score of Pricing page: 72 (66–75)" });
    expect(link.getAttribute("href")).toBe("/p/proj_1/scores/run_7");
    expect(within(first).getByText(/9 Mar 2026/)).toBeTruthy();
    expect(within(second).getByText("Not scored yet")).toBeTruthy();
    expect(within(second).getByRole("link", { name: "Score a page with Buying committee" })).toBeTruthy();
  });

  it("heads each card with its avatar, or its initials until one is drawn, in both views", async () => {
    fakeServer({ [CARDS]: () => json([cardListing({ avatar: AVATAR }), twoCards()[1]]) });
    const { user } = await renderScreens(scorecardsScreens, path);
    /** The drawn card shows its picture as decoration; the other holds the place with its initials. */
    const expectFaces = async (view: string) => {
      const list = await screen.findByRole("list", { name: "Scorecards" });
      expect(list.dataset.view).toBe(view);
      const [, drawn, waiting] = within(list).getAllByRole("listitem");
      const picture = drawn.querySelector("img.scorecard-avatar");
      expect(picture?.getAttribute("src"), `${view}: the card's own avatar`).toBe(AVATAR);
      expect(picture?.getAttribute("alt"), `${view}: decoration, since the name beside it says what it is`).toBe("");
      expect(within(drawn).queryByRole("img"), `${view}: so it is not announced as an image`).toBeNull();
      const placeholder = waiting.querySelector(".scorecard-avatar[data-initials]");
      expect(placeholder?.textContent, `${view}: "Buying committee" holds its place as BC`).toBe("BC");
      expect(placeholder?.getAttribute("aria-hidden"), `${view}: the initials are not read out`).toBe("true");
    };
    await expectFaces("grid");
    await user.click(screen.getByRole("radio", { name: "List" }));
    await expectFaces("list");
  });

  it("asks once for the avatar of each card that has none and none under way, and for no other", async () => {
    const drawing = (id: string) => `POST /api/projects/proj_1/scorecards/${id}/avatar`;
    const cards = [
      cardListing({ scorecard_revision_id: "card_drawn", scorecard_id: "scl_a", name: "Drawn", avatar: AVATAR }),
      cardListing({ scorecard_revision_id: "card_new", scorecard_id: "scl_b", name: "Never asked" }),
      cardListing({
        scorecard_revision_id: "card_busy",
        scorecard_id: "scl_c",
        name: "Under way",
        avatar_job: job({ state: "running" }),
      }),
      cardListing({
        scorecard_revision_id: "card_failed",
        scorecard_id: "scl_d",
        name: "Failed",
        avatar_job: job({ state: "failed" }),
      }),
    ];
    const api = fakeServer({
      [CARDS]: () => json(cards),
      // The server's answer: a job now under way, which the next reading of the list carries.
      [drawing("card_new")]: () => json((cards[1].avatar_job = job({ id: "job_b", state: "queued" })), 201),
      // A workspace at its cap is refused; the card keeps its failed job and its initials.
      [drawing("card_failed")]: () => failure(409, "This workspace has started this 40 times in the last 24 hours."),
    });
    const { user } = await renderScreens(scorecardsScreens, path);
    await screen.findByRole("list", { name: "Scorecards" });
    const sent = (id: string) => api.sent("POST", `/api/projects/proj_1/scorecards/${id}/avatar`);
    await waitFor(() => expect(sent("card_new"), "a card never asked for is asked for").toHaveLength(1));
    await waitFor(() => expect(sent("card_failed"), "a failed attempt is tried again on this visit").toHaveLength(1));
    // The list is read again after the requests settle, and the view is switched: neither asks a second time.
    await waitFor(() => expect(api.sent("GET", "/api/projects/proj_1/scorecards").length).toBeGreaterThan(1));
    await user.click(screen.getByRole("radio", { name: "List" }));
    await screen.findByRole("link", { name: "Failed" });
    expect(sent("card_new"), "once per visit").toHaveLength(1);
    expect(sent("card_failed"), "a refusal is not retried in a loop").toHaveLength(1);
    expect(sent("card_drawn"), "a card with its avatar asks for nothing").toHaveLength(0);
    expect(sent("card_busy"), "nor does one being drawn").toHaveLength(0);
    expect(screen.queryByRole("alert"), "a refused avatar is not an error the founder needs to see").toBeNull();
  });

  it("switches to rows and remembers the choice on the next visit", async () => {
    fakeServer();
    const first = await renderScreens(scorecardsScreens, path);
    await screen.findByRole("list", { name: "Scorecards" });
    await first.user.click(screen.getByRole("radio", { name: "List" }));
    expect(screen.getByRole("list", { name: "Scorecards" }).dataset.view).toBe("list");
    expect(screen.getByRole("link", { name: "Pricing page" }).getAttribute("href")).toBe(path + "/card_1");
    first.unmount();
    await renderScreens(scorecardsScreens, path);
    expect((await screen.findByRole("list", { name: "Scorecards" })).dataset.view, "still rows").toBe("list");
  });

  it("offers a new scorecard as the first item of the grid and of the list, and not in the header", async () => {
    fakeServer();
    const { user } = await renderScreens(scorecardsScreens, path);
    /** The dashed item that leads the collection, ahead of the cards themselves. */
    const expectAddFirst = async (view: string) => {
      const list = await screen.findByRole("list", { name: "Scorecards" });
      expect(list.dataset.view).toBe(view);
      const items = within(list).getAllByRole("listitem");
      expect(items, `${view}: the add item and the two cards`).toHaveLength(3);
      expect(
        within(items[0]).getByRole("link", { name: "New scorecard" }).getAttribute("href"),
        `${view}: it opens the wizard`,
      ).toBe(path + "/new/start");
    };
    await expectAddFirst("grid");
    expect(screen.getByRole("list", { name: "Scorecards" }).dataset.min, "the smaller cards").toBe("xs");
    await user.click(screen.getByRole("radio", { name: "List" }));
    await expectAddFirst("list");
    expect(screen.getAllByRole("link", { name: "New scorecard" }), "the collection's is the only one").toHaveLength(1);
    expect(document.querySelectorAll(".screen-head .btn-pri"), "the header has no primary action").toHaveLength(0);
  });

  it("offers a new scorecard when there are none, and says every score uses one", async () => {
    fakeServer({ [CARDS]: () => json([]) });
    await renderScreens(scorecardsScreens, path);
    expect(await screen.findByText(/Create a scorecard with or without/)).toBeTruthy();
    expect(
      screen.getAllByRole("link", { name: "New scorecard" }).map((link) => link.getAttribute("href")),
      "the empty state's opens the wizard",
    ).toEqual([path + "/new/start"]);
    expect(document.querySelectorAll(".btn-pri"), "it is the screen's one primary action").toHaveLength(1);
  });

  it("keeps the selected scorecards usable through a temporary refresh failure and retry", async () => {
    let offline = false;
    fakeServer({ [CARDS]: () => (offline ? failure(503, "Refresh unavailable.") : json(twoCards())) });
    const { queryClient, user } = await renderScreens(scorecardsScreens, path);
    const link = await screen.findByRole("link", { name: "Pricing page" });
    link.focus();
    offline = true;
    await queryClient.invalidateQueries({ queryKey: keys.scorecards("proj_1") });
    expect(await screen.findByText("Refresh unavailable.")).toBeTruthy();
    expect(document.activeElement).toBe(link);
    offline = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByText("Refresh unavailable.")).toBeNull());
    expect(link.isConnected).toBe(true);
  });

  it("offers a retry after the scorecards fail to load", async () => {
    let available = false;
    fakeServer({ [CARDS]: () => (available ? json([cardListing()]) : failure(500, "Unavailable.")) });
    const { user } = await renderScreens(scorecardsScreens, path);
    await screen.findByText("Scorecards could not be loaded");
    available = true;
    await user.click(screen.getByRole("button", { name: /retry|try again/i }));
    expect(await screen.findByRole("link", { name: "Pricing page" })).toBeTruthy();
  });

  it("lists the scorecards alone, without the project's scoring runs", async () => {
    const api = fakeServer({ [RUNS]: () => json([scoreRun({ id: "run_3", job: job({ state: "running" }) })]) });
    await renderScreens(scorecardsScreens, path);
    await screen.findByRole("list", { name: "Scorecards" });
    expect(screen.queryByRole("heading", { name: "Scoring runs" })).toBeNull();
    expect(screen.queryByRole("grid", { name: "Scoring runs" })).toBeNull();
    expect(api.sent("GET", "/api/projects/proj_1/score-runs"), "the runs are not asked for").toHaveLength(0);
  });

  it("follows the project's event stream, so a new score or avatar reaches the page", async () => {
    const api = fakeServer();
    await renderScreens(scorecardsScreens, path);
    await waitFor(() => expect(api.sent("GET", "/api/projects/proj_1/events").length).toBeGreaterThan(0));
  });

  it("passes a page and improvement on to the chosen card from either view", async () => {
    fakeServer();
    const { user } = await renderScreens(
      scorecardsScreens,
      path + "?url=https%3A%2F%2Facme.example%2Fpricing&improvement=imp_1",
    );
    const target = path + "/card_1?tab=score&url=https%3A%2F%2Facme.example%2Fpricing&improvement=imp_1";
    expect((await screen.findByRole("link", { name: "Pricing page" })).getAttribute("href")).toBe(target);
    await user.click(screen.getByRole("radio", { name: "List" }));
    expect((await screen.findByRole("link", { name: "Score a page with Pricing page" })).getAttribute("href")).toBe(
      target,
    );
  });
});

describe("the old Scoring address", () => {
  it("redirects to the scorecards, keeping the page and improvement it carried", async () => {
    fakeServer();
    const { address } = await renderScreens(
      scorecardsScreens,
      "/p/proj_1/scores?url=https%3A%2F%2Fa.example&improvement=i1",
    );
    await waitFor(() => expect(address()).toBe(path + "?url=https%3A%2F%2Fa.example&improvement=i1"));
    expect(await screen.findByRole("heading", { level: 1, name: "Scoring" })).toBeTruthy();
  });
});

it("quotes and starts one panel with both selected revisions", async () => {
  const root = "/api/projects/proj_1";
  const api = fakeServer({
    [`POST ${root}/billing/quote`]: () =>
      json({
        id: "job_panel",
        maximum_credits: "4",
        shortfall_credits: "0",
        workspace_id: "workspace_1",
        standard_credits: "4",
        premium_credits: "12",
      }),
    [`POST ${root}/score-runs`]: () =>
      json(
        scoreRun({
          id: "run_panel",
          scorecard_revision_ids: ["card_2", "card_1"],
          evaluation_summaries: [runCard({ scorecard_revision_id: "card_2" }), runCard()],
          job: job({ state: "queued" }),
        }),
        201,
      ),
  });
  const { user, address } = await renderScreens(scorecardsScreens, path);
  await user.click(await screen.findByRole("button", { name: "Run a panel" }));
  await user.click(screen.getByRole("checkbox", { name: /Buying committee/ }));
  expect(api.sent("POST", `${root}/billing/quote`)).toHaveLength(0);
  await user.click(screen.getByRole("checkbox", { name: /Pricing page/ }));
  await screen.findByRole("button", { name: "Start scoring" });
  await waitFor(() =>
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Start scoring" }).disabled).toBe(false),
  );
  await user.click(screen.getByRole("button", { name: "Start scoring" }));
  await waitFor(() => expect(address()).toBe("/p/proj_1/scores/run_panel"));
  expect(api.sent("POST", `${root}/billing/quote`).at(-1)?.body).toMatchObject({
    scorecard_revision_ids: ["card_2", "card_1"],
  });
  expect(api.sent("POST", `${root}/score-runs`).map((call) => call.body)).toEqual([
    {
      scoring_input: { kind: "web", url: "https://acme.example" },
      judge_id: "standard",
      quote_id: "job_panel",
      scorecard_revision_ids: ["card_2", "card_1"],
    },
  ]);
});

it("keeps the current source and Judge for panel checkout after changing a restored draft", async () => {
  const id = "doc_1234567890abcdef";
  const selection = "panel=1&card=card_2&card=card_1";
  const pricing = "/api/projects/proj_1/billing/quote";
  fakeServer({
    [`GET /api/projects/proj_1/documents/${id}`]: () =>
      json({
        document_id: id,
        evidence_id: "evd_1234567890abcdef",
        filename: "Pricing.docx",
        page_count: 1,
        state: "ready",
        detail: null,
      }),
    "GET /api/projects/proj_1/judges": () =>
      json({
        judges: [
          { id: "standard", name: "Standard", credits_per_scorecard: "1" },
          { id: "judge_quick", name: "Quick", credits_per_scorecard: "0.375" },
        ],
      }),
    [`POST ${pricing}`]: () =>
      json({
        id: "quote_1",
        maximum_credits: "2",
        shortfall_credits: "1",
        workspace_id: "workspace_1",
        standard_credits: "2",
        premium_credits: "6",
      }),
  });
  const { user } = await renderScreens(
    scorecardsScreens,
    `${path}?${selection}&source=document&document=${id}&judge=judge_quick`,
  );
  expect(await screen.findByText("1 page ready")).toBeTruthy();
  await user.click(screen.getByRole("radio", { name: "Web page" }));
  await user.click(await screen.findByRole("button", { name: /Quick · 0.375 credits per card/ }));
  await user.click(await screen.findByRole("option", { name: /Standard · 1 credit per card/ }));
  const link = await screen.findByRole("link", { name: "Buy credits" });
  const cart = new URL(link.getAttribute("href")!, "https://app.example");

  expect(cart.searchParams.get("return")).toBe(`${path}?${selection}&judge=standard&url=https%3A%2F%2Facme.example`);
});

it("removes unselected cards and clears the draft selection when panel setup closes", async () => {
  fakeServer();
  const { user, address } = await renderScreens(scorecardsScreens, path);
  await user.click(await screen.findByRole("button", { name: "Run a panel" }));
  const choice = screen.getByRole("checkbox", { name: /Pricing page/ });
  await user.click(choice);
  expect(address()).toContain("card=card_1");
  await user.click(choice);
  expect(address()).not.toContain("card=card_1");
  await user.click(choice);
  await user.click(screen.getByRole("button", { name: "Close panel setup" }));
  expect(address()).toBe(path);
  await user.click(screen.getByRole("button", { name: "Run a panel" }));
  expect(screen.getByRole<HTMLInputElement>("checkbox", { name: /Pricing page/ }).checked).toBe(false);
});
