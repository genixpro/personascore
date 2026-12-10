// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The scorecard creation wizard through its routes (`/p/:project/scorecards/new/:step`): each of the three ways to
 * start reaching a created card, each way of choosing judges, what each step refuses to go on without, a persona
 * page's link starting with that persona chosen, and a proposal that fails. The API is a fake that records what was
 * sent (api_testing.ts).
 */
import { cleanup, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { failure, fakeApi as fakeServer, json } from "@/general/frontend/backend_api/api_testing";
import { keys } from "@/general/frontend/backend_api/client";
import type { CommitteeOut, DraftOut, TemplateOut } from "@/general/frontend/backend_api/types";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { persona } from "@/personas/frontend/personas_testing";
import { draftKey } from "./ScorecardWizard";
import { cardDetail, job } from "./scorecards_testing";
import { scorecardsScreens } from "./screens";

const CARDS = "/api/projects/proj_1/scorecards";
const PERSONAS = "GET /api/projects/proj_1/personas";
const COMMITTEES = "/api/projects/proj_1/committees";
/** The Based on step reads all three sources at once; most cases have nothing in the ones they do not name. */
const fakeApi = (answers: Parameters<typeof fakeServer>[0]) =>
  fakeServer({
    "GET /api/persona-directory": () => json({ reviewer: false, entries: [] }),
    [PERSONAS]: () => json([]),
    [`GET ${COMMITTEES}`]: () => json([]),
    ...answers,
  });
const SOURCED = "A persona or committee";

function committee(overrides: Partial<CommitteeOut> = {}): CommitteeOut {
  return {
    id: "com_1",
    project_id: "proj_1",
    name: "Procurement",
    description: "",
    members: [
      {
        persona_ref: null,
        available: true,
        buying_role: null,
        persona_id: "per_2",
        name: "CFO",
        persona_color: "teal",
        character: null,
        authoring_weight: 4,
      },
    ],
    created_at: "2026-03-07T09:00:00Z",
    ...overrides,
  };
}
const PROCUREMENT = committee();
const TWO = () =>
  json([persona({ id: "per_1", name: "Founder" }), persona({ id: "per_2", name: "Finance lead", segment: "" })]);
const ANCHORS = [
  { score: 0, text: "Hidden." },
  { score: 100, text: "Upfront." },
];
const TEMPLATE: TemplateOut = {
  template: "first_impression",
  name: "First impression",
  visit: "A first visit from a search result.",
  criteria: [{ id: "relevance", title: "Does it speak to me?", weight: 1, anchors: ANCHORS }],
};

/** Open the wizard at `address` (its start by default) and wait for its step strip. */
async function open(address = "/p/proj_1/scorecards/new") {
  const rendered = await renderScreens(scorecardsScreens, address);
  await screen.findByRole("navigation", { name: "Scorecard authoring steps" });
  return rendered;
}
const next = () => screen.getByRole("button", { name: "Next" });
type User = Awaited<ReturnType<typeof open>>["user"];
/**
 * Put `text` into the text field named `name` as a founder pasting it would. Typing it a key at a time re-renders
 * the whole wizard per character, which is too slow for CI's runners under coverage; what a field does with each
 * key is the kit's to test, not the wizard's.
 */
async function fill(user: User, name: RegExp, text: string) {
  await user.click(screen.getByRole("textbox", { name }));
  await user.paste(text);
}
const disabled = (e: HTMLElement) => e.hasAttribute("disabled") || e.getAttribute("aria-disabled") === "true";

afterEach(() => sessionStorage.clear());

describe("ScorecardWizard", () => {
  it.each([
    ["the personas", PERSONAS, "Personas could not be loaded"],
    ["the committees", `GET ${COMMITTEES}`, "Committees could not be loaded"],
  ])("retries the failed read of %s without restarting the draft", async (_source, route, title) => {
    let ready = false;
    fakeApi({ [route]: () => (ready ? json([]) : failure(503, "Source unavailable.")) });
    const { user, address } = await open();
    await user.click(screen.getByRole("radio", { name: "Start from a template" }));
    await user.click(next());
    await user.click(screen.getByRole("radio", { name: SOURCED }));
    expect(await screen.findByText("Source unavailable.")).toBeTruthy();
    expect(screen.getByText(title), "the source that failed is named").toBeTruthy();
    expect(screen.queryByText("No personas or committees yet"), "a failed read is not an empty one").toBeNull();
    ready = true;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("No personas or committees yet")).toBeTruthy();
    expect(address()).toBe("/p/proj_1/scorecards/new/authoring-source");
  });

  it("offers only calibrated ways to start", async () => {
    fakeApi({});
    await open();
    expect(screen.getByRole("radio", { name: "Describe it in your own words" })).toBeTruthy();
    expect(screen.getByRole("radio", { name: "Start from a template" })).toBeTruthy();
    expect(screen.queryByRole("radio", { name: "Start blank" })).toBeNull();
    expect(disabled(next())).toBe(true);
  });

  it("previews a template and sends only its identifier when publishing", async () => {
    const api = fakeApi({
      [`GET ${CARDS}/templates`]: () => json([TEMPLATE]),
      [`POST ${CARDS}`]: () => json(cardDetail({ scorecard_revision_id: "card_new" }), 201),
    });
    const { user, address } = await open();
    await user.click(screen.getByRole("radio", { name: "Start from a template" }));
    await user.click(next());
    await user.click(screen.getByRole("radio", { name: "No source" }));
    await user.click(next());
    await fill(user, /^Name/, "First look");
    await user.click(next());

    await user.click(await screen.findByRole("radio", { name: "First impression" }));
    await user.click(screen.getByRole("button", { name: /Does it speak to me/ }));
    expect(screen.queryByRole("textbox", { name: /^Question/ })).toBeNull();
    await user.click(next());
    await user.click(screen.getByRole("button", { name: "Create scorecard" }));
    await waitFor(() => expect(address()).toBe("/p/proj_1/scorecards/card_new"));
    expect(api.sent("POST", CARDS)[0]?.body).toMatchObject({
      origin: "template",
      template: "first_impression",
      authoring_source: { kind: "none", persona_ids: [] },
      draft_id: null,
    });
  });

  it("proposes a described card's questions for the chosen personas, then publishes the calibrated preview without editing", async () => {
    let answer: DraftOut = {
      job: job({ id: "job_d", state: "running", done: 0, total: 1 }),
      draft_id: null,
      criteria: null,
    };
    const api = fakeApi({
      [PERSONAS]: TWO,
      [`POST ${CARDS}/drafts`]: () => json(job({ id: "job_d", state: "queued" }), 201),
      [`GET ${CARDS}/drafts/by-job/job_d`]: () => json(answer),
      [`POST ${CARDS}`]: () => json(cardDetail({ scorecard_revision_id: "card_new" }), 201),
    });
    const { user, address, queryClient } = await open();
    await user.click(screen.getByRole("radio", { name: "Describe it in your own words" }));
    await user.click(next());
    await user.click(screen.getByRole("radio", { name: SOURCED }));
    expect(await screen.findByText("Choose a persona or a committee.")).toBeTruthy();
    expect(disabled(next())).toBe(true);
    // One source informs a card: choosing a second persona replaces the first.
    await user.click(screen.getByRole("radio", { name: "Founder" }));
    await user.click(screen.getByRole("radio", { name: "Finance lead" }));
    expect(screen.queryByText("Choose a persona or a committee.")).toBeNull();
    await user.click(next());

    await fill(user, /^Name/, "Committee");
    expect(disabled(next())).toBe(true);
    await fill(user, /What should this scorecard judge/, "Will they all agree?");
    await user.click(next());

    expect(await screen.findByRole("heading", { name: "Calibrating the scorecard" })).toBeTruthy();
    expect(api.sent("POST", `${CARDS}/drafts`)[0]?.body).toMatchObject({
      name: "Committee",
      description: "Will they all agree?",
      authoring_source: { kind: "personas", persona_ids: ["per_2"] },
    });
    answer = {
      job: job({ id: "job_d" }),
      draft_id: "scd_d",
      criteria: [{ id: "agree", title: "Would they agree?", weight: 100, anchors: ANCHORS }],
    };
    // The wizard asks again every two seconds while the job runs; ask now rather than wait out the interval.
    await queryClient.invalidateQueries({ queryKey: keys.scorecardDraft("proj_1", "job_d") });
    expect(await screen.findByRole("button", { name: /Would they agree/ })).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: /^Question/ })).toBeNull();
    await user.click(next());
    expect(screen.getByText("Finance lead")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Create scorecard" }));
    await waitFor(() => expect(address()).toBe("/p/proj_1/scorecards/card_new"));
    expect(api.sent("POST", CARDS)[0]?.body).toMatchObject({
      origin: "described",
      description: "Will they all agree?",
      draft_id: "scd_d",
    });
  });

  it("publishes a regenerated preview against its pinned revision", async () => {
    const base = cardDetail({ name: "Pricing", description: "Judge clarity.", authoring_source: { kind: "none" } });
    const api = fakeApi({
      [`GET ${CARDS}/card_1`]: () => json(base),
      [`POST ${CARDS}/drafts`]: () => json(job({ id: "job_new", state: "queued" })),
      [`GET ${CARDS}/drafts/by-job/job_new`]: () =>
        json({ job: job(), draft_id: "scd_new", criteria: TEMPLATE.criteria }),
      [`POST ${CARDS}/scl_1/revisions`]: () =>
        json(cardDetail({ scorecard_revision_id: "card_new", revision_number: 2 })),
    });
    const { user, address } = await open("/p/proj_1/scorecards/new/criteria?regenerate=card_1");
    expect(await screen.findByRole("button", { name: /Does it speak to me/ })).toBeTruthy();
    expect(api.sent("POST", `${CARDS}/drafts`)[0]?.body).toMatchObject({
      base_scorecard_revision_id: "card_1",
      description: "Judge clarity.",
    });
    await user.click(next());
    await user.click(screen.getByRole("button", { name: "Publish revision" }));
    await waitFor(() => expect(address()).toBe("/p/proj_1/scorecards/card_new"));
    expect(api.sent("POST", `${CARDS}/scl_1/revisions`)[0]?.body).toEqual({
      draft_id: "scd_new",
      base_scorecard_revision_id: "card_1",
    });
  });

  it("says why a proposal failed and offers to propose again", async () => {
    sessionStorage.setItem(
      draftKey("proj_1"),
      JSON.stringify({ origin: "described", kind: "none", name: "Pricing", description: "Plain?", job: "job_d" }),
    );
    const api = fakeApi({
      [`GET ${CARDS}/drafts/by-job/job_d`]: () =>
        json({ job: job({ id: "job_d", state: "failed", error: "No usable questions." }), criteria: null }),
      [`POST ${CARDS}/drafts`]: () => failure(409, "This is already running. Wait for it to finish."),
    });
    const { user } = await open("/p/proj_1/scorecards/new/criteria");
    expect(await screen.findByText("No usable questions.")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Generate again" }));
    expect(await screen.findByText("This is already running. Wait for it to finish.")).toBeTruthy();
    expect(api.sent("POST", `${CARDS}/drafts`)).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Write them myself" })).toBeNull();
  });

  it("discards a proposal that arrives after the inputs were changed", async () => {
    sessionStorage.setItem(
      draftKey("proj_1"),
      JSON.stringify({ origin: "described", kind: "none", name: "Pricing", description: "Plain?" }),
    );
    let finishOldProposal: (response: Response) => void = () => {};
    const held = new Promise<Response>((resolve) => {
      finishOldProposal = resolve;
    });
    const api = fakeApi({
      [`POST ${CARDS}/drafts`]: ({ body }) =>
        (body as { description: string }).description === "Plain?" ? held : json(job({ id: "job_new" }), 201),
      [`GET ${CARDS}/drafts/by-job/job_old`]: () =>
        json({ job: job(), draft_id: "scd_new", criteria: TEMPLATE.criteria }),
      [`GET ${CARDS}/drafts/by-job/job_new`]: () =>
        json({ job: job(), criteria: [{ ...TEMPLATE.criteria[0], title: "Does it explain the new terms?" }] }),
    });
    const { user, queryClient } = await open("/p/proj_1/scorecards/new/criteria");
    await waitFor(() => expect(api.sent("POST", `${CARDS}/drafts`)).toHaveLength(1));
    await user.click(screen.getByRole("link", { name: "Back" }));
    await user.clear(screen.getByRole("textbox", { name: /What should this scorecard judge/ }));
    await fill(user, /What should this scorecard judge/, "Judge the new terms.");
    finishOldProposal(json(job({ id: "job_old" }), 201));
    await waitFor(() => expect(queryClient.isMutating()).toBe(0));

    await user.click(next());
    expect(await screen.findByRole("button", { name: /Does it explain the new terms/ })).toBeTruthy();
    expect(api.sent("GET", `${CARDS}/drafts/by-job/job_old`)).toHaveLength(0);
  });

  it("moves focus into the next step, so a keyboard user carries on where they were", async () => {
    fakeApi({});
    const { user } = await open();
    await user.click(screen.getByRole("radio", { name: "Start from a template" }));
    await user.tab();
    await user.tab();
    expect(document.activeElement).toBe(next());
    await user.keyboard("{Enter}");
    await screen.findByRole("radio", { name: "No source" });
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("radio", { name: SOURCED })));
    await user.click(screen.getByRole("radio", { name: "No source" }));
    await user.click(next());
    // A step that focuses its own first field keeps that focus.
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("textbox", { name: /^Name/ })));
  });

  it("starts with the persona from a persona page chosen, and keeps later steps closed until earlier ones are done", async () => {
    fakeApi({ [PERSONAS]: TWO });
    const { user, address } = await open("/p/proj_1/scorecards/new/review?persona=per_2");
    expect(address()).toBe("/p/proj_1/scorecards/new/start");
    await user.click(screen.getByRole("radio", { name: "Start from a template" }));
    await user.click(next());
    expect(screen.getByRole<HTMLInputElement>("radio", { name: SOURCED }).checked).toBe(true);
    expect((await screen.findByRole<HTMLInputElement>("radio", { name: "Finance lead" })).checked).toBe(true);
    expect(disabled(next())).toBe(false);
  });

  it("says when there is nothing to choose from, and keeps Next closed", async () => {
    fakeApi({});
    const { user } = await open();
    await user.click(screen.getByRole("radio", { name: "Start from a template" }));
    await user.click(next());
    await user.click(screen.getByRole("radio", { name: SOURCED }));
    expect(await screen.findByText("No personas or committees yet")).toBeTruthy();
    expect(disabled(next())).toBe(true);
  });

  it("lets a saved committee judge, offering only committees with someone on them", async () => {
    const api = fakeApi({
      [`GET ${CARDS}/templates`]: () => json([TEMPLATE]),
      [`GET ${COMMITTEES}`]: () => json([PROCUREMENT, committee({ id: "com_empty", name: "Empty", members: [] })]),
      [`POST ${CARDS}`]: () => json(cardDetail({ scorecard_revision_id: "card_new" }), 201),
    });
    const { user, address } = await open();
    await user.click(screen.getByRole("radio", { name: "Start from a template" }));
    await user.click(next());
    await user.click(screen.getByRole("radio", { name: SOURCED }));
    expect(disabled(next()), "a source must be chosen first").toBe(true);
    // Committees are in the same list as personas, each naming its members.
    await user.click(await screen.findByRole("radio", { name: "Procurement", description: "Committee · CFO" }));
    expect(screen.queryByRole("radio", { name: "Empty" })).toBeNull();
    await user.click(next());
    await fill(user, /^Name/, "Pricing");
    await user.click(next());
    await user.click(await screen.findByRole("radio", { name: "First impression" }));
    await user.click(next());
    expect(await screen.findByText("Procurement")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Create scorecard" }));
    await waitFor(() => expect(address()).toBe("/p/proj_1/scorecards/card_new"));
    expect(api.sent("POST", CARDS)[0]?.body).toMatchObject({
      authoring_source: { kind: "committee", persona_ids: [], committee_id: "com_1" },
    });
  });

  it("sends the founder to make a committee and, back again, keeps the draft with that committee chosen", async () => {
    fakeApi({ [PERSONAS]: TWO });
    const { user } = await open();
    await user.click(screen.getByRole("radio", { name: "Start from a template" }));
    await user.click(next());
    await user.click(screen.getByRole("radio", { name: SOURCED }));
    const make = await screen.findByRole("link", { name: "New committee" });
    expect(make.getAttribute("href")).toBe(
      `/p/proj_1/personas/committees/new?return=${encodeURIComponent("/p/proj_1/scorecards/new/authoring-source")}`,
    );
    cleanup();
    fakeApi({ [`GET ${COMMITTEES}`]: () => json([PROCUREMENT]) });
    await open("/p/proj_1/scorecards/new/authoring-source?committee=com_1");
    expect(screen.getByRole<HTMLInputElement>("radio", { name: SOURCED }).checked).toBe(true);
    expect(await screen.findByRole("radio", { name: "Procurement", checked: true })).toBeTruthy();
    expect(disabled(next())).toBe(false);
  });

  it("keeps template questions after returning with a newly created committee", async () => {
    sessionStorage.setItem(
      draftKey("proj_1"),
      JSON.stringify({
        origin: "template",
        kind: "committee",
        name: "Pricing",
        template: TEMPLATE.template,
        criteria: TEMPLATE.criteria,
      }),
    );
    fakeApi({ [`GET ${COMMITTEES}`]: () => json([PROCUREMENT]), [`GET ${CARDS}/templates`]: () => json([TEMPLATE]) });
    const { user } = await open("/p/proj_1/scorecards/new/authoring-source?committee=com_1");
    await screen.findByRole("radio", { name: "Procurement", checked: true });
    await user.click(next());
    await user.click(next());
    expect(await screen.findByRole("radio", { name: "First impression", checked: true })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Does it speak to me/ })).toBeTruthy();
    expect(disabled(next())).toBe(false);
  });
});

it("keeps inputs and earlier steps available while calibration is queued", async () => {
  sessionStorage.setItem(
    draftKey("proj_1"),
    JSON.stringify({ origin: "described", kind: "none", name: "Pricing", description: "Plain?", job: "job_d" }),
  );
  fakeApi({
    [`GET ${CARDS}/drafts/by-job/job_d`]: () =>
      json({ job: job({ id: "job_d", state: "queued", total: 10, done: 0 }), criteria: null }),
  });
  const { user } = await open("/p/proj_1/scorecards/new/criteria");
  expect(await screen.findByText("The scorecard is in the queue.")).toBeTruthy();
  expect(disabled(next())).toBe(true);
  await user.click(screen.getByRole("link", { name: "Back" }));
  expect(screen.getByRole<HTMLInputElement>("textbox", { name: /^Name/ }).value).toBe("Pricing");
});

it("sends an approved shared persona as the scorecard's source without copying it", async () => {
  const api = fakeApi({
    [PERSONAS]: () => json([]),
    "GET /api/persona-directory": () =>
      json({
        reviewer: false,
        entries: [{ id: "listing_buyer", name: "Purchasing agent", segment: "Procurement", character: null }],
      }),
    [`POST ${CARDS}/drafts`]: () => json(job({ id: "job_d", state: "queued" }), 201),
    [`GET ${CARDS}/drafts/by-job/job_d`]: () => json({ job: job({ id: "job_d", state: "running" }), criteria: null }),
  });
  const { user } = await open();
  await user.click(screen.getByRole("radio", { name: "Describe it in your own words" }));
  await user.click(next());
  await user.click(screen.getByRole("radio", { name: SOURCED }));
  await user.click(await screen.findByRole("radio", { name: "Purchasing agent" }));
  await user.click(next());
  await fill(user, /^Name/, "Buyer clarity");
  await fill(user, /What should this scorecard judge/, "Can a buyer find the terms?");
  await user.click(next());
  expect(await screen.findByRole("heading", { name: "Calibrating the scorecard" })).toBeTruthy();
  expect(api.sent("POST", `${CARDS}/drafts`)[0]?.body).toMatchObject({
    authoring_source: { kind: "personas", persona_refs: [{ kind: "shared", listing_id: "listing_buyer" }] },
  });
  expect(api.calls.some((call) => call.path.includes("/import/"))).toBe(false);
});
