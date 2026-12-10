// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * One persona through its route (`/p/:project/personas/:persona`), shown as its profile, in each state its research
 * can be in: never researched (the explanation and the price button), priced and confirmed, queued and running
 * (progress), failed (the reason, with any earlier findings kept), researched (the findings, with the claims no
 * source was found for kept apart) and refused (the server's sentence by the button); then its Scorecards tab. The
 * profile's own layout is tested in profile/. The API is a fake (api_testing.ts); the project's event stream is
 * left unanswered, so the screen falls back to asking again.
 */
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { failure, fakeApi, json, type ApiCall } from "@/general/frontend/backend_api/api_testing";
import type { PersonaDetailOut } from "@/general/frontend/backend_api/types";
import { characterLabel } from "@/general/frontend/ui/display/Chips";
import { keys } from "@/general/frontend/backend_api/client";
import { newQueryClient } from "@/general/frontend/ui/testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { personaDetail, researchedPersona, researchJob } from "./personas_testing";
import { personasScreens } from "./screens";

const PERSONA_PATH = "/api/projects/proj_1/personas/pers_1";
const PERSONA = `GET ${PERSONA_PATH}`;
/** Starting research with the confirmed quote `quote_1`. */
const RESEARCH_PATH = `${PERSONA_PATH}/research?quote_id=quote_1`;
const START = `POST ${RESEARCH_PATH}`;
const QUOTE_PATH = "/api/projects/proj_1/billing/quote";
const QUOTE = `POST ${QUOTE_PATH}`;
/** The server's price for one research run: six credits, which the workspace can afford. */
const QUOTED = () => json({ id: "quote_1", maximum_credits: "6", shortfall_credits: "0", workspace_id: "workspace_1" });

/** Open `pers_1` of `proj_1`, which the fake server answers with `persona` and prices research at six credits. */
async function renderPersona(
  persona: PersonaDetailOut,
  routes: Record<string, (call: ApiCall) => Response | Promise<Response>> = {},
) {
  const api = fakeApi({ [PERSONA]: () => json(persona), [QUOTE]: QUOTED, ...routes });
  const rendered = await renderScreens(personasScreens, "/p/proj_1/personas/pers_1");
  // The page's heading is the persona's name: wait for it, so each test starts from a drawn persona.
  await screen.findByRole("heading", { level: 1, name: characterLabel(persona.name, persona.character) });
  return { ...rendered, api };
}

/** A research run on its second step of two. */
const running = () => researchJob({ state: "running", stage: "Checking the sources", done: 1, finished_at: null });
/** A research run that ended without findings. */
const failed = () => researchJob({ state: "failed", done: 0, error: "The model could not be reached. Try again." });

/** The button that asks for research's price, shown whenever no run is working. */
const priceButton = () => screen.getByRole<HTMLButtonElement>("button", { name: "Get research price" });
/** The research button shown, disabled, while a run works. */
const busyButton = () => screen.getByRole<HTMLButtonElement>("button", { name: /^Research (this persona|again)$/ });

/** Ask for the price, then confirm it, as a founder starting research does. */
async function startResearch(user: { click: (e: Element) => Promise<void> }) {
  await user.click(priceButton());
  await user.click(await screen.findByRole("button", { name: "Confirm · 6 credits" }));
}

afterEach(() => vi.useRealTimers());

describe("PersonaDetailScreen for a persona never researched", () => {
  it("uses only the selected project and record for a pending profile heading", async () => {
    const queryClient = newQueryClient();
    const selected = personaDetail({ id: "pers_1", name: "Chosen buyer" });
    queryClient.setQueryData(keys.personas("proj_1"), [personaDetail({ id: "other", name: "Wrong buyer" }), selected]);
    queryClient.setQueryData(keys.personas("other"), [personaDetail({ id: "pers_1", name: "Wrong workspace" })]);
    let release!: (response: Response) => void;
    const held = new Promise<Response>((resolve) => {
      release = resolve;
    });
    fakeApi({ [PERSONA]: () => held });
    await renderScreens(personasScreens, "/p/proj_1/personas/pers_1", { queryClient });
    expect(screen.getByRole("heading", { level: 1 }).textContent).toContain("Chosen buyer");
    expect(screen.getByText("Loading the persona…")).toBeTruthy();
    release(json(selected));
    expect(await screen.findByRole("button", { name: "Get research price" })).toBeTruthy();
  });

  it.each([503, 401, 403, 404])("handles refresh status %i while the profile is open", async (status) => {
    const queryClient = newQueryClient();
    const detail = personaDetail();
    queryClient.setQueryData(keys.persona("proj_1", "pers_1"), detail);
    fakeApi({ [PERSONA]: () => failure(status, "Refresh failed.") });
    await renderScreens(personasScreens, "/p/proj_1/personas/pers_1", { queryClient });
    const header = screen.getByRole("heading", { level: 1 });
    const button = priceButton();
    button.focus();
    await queryClient.invalidateQueries({ queryKey: keys.persona("proj_1", "pers_1") });
    await screen.findByText("Refresh failed.");
    expect(document.activeElement === button, "a transient refresh preserves keyboard focus").toBe(status === 503);
    expect(header.isConnected, "only a transient failure preserves the mounted profile").toBe(status === 503);
  });

  it("shows who the persona is: name, where they work, description and part in the purchase", async () => {
    await renderPersona(
      personaDetail({
        name: "Head of Product",
        segment: "20 to 80 person B2B software companies",
        description: "Owns the roadmap.",
        buying_role: "evaluator",
        default_committee_weight: 3,
      }),
    );
    expect(
      screen.getByRole("heading", { level: 1, name: "Jim the Head of Product" }),
      "the name heads the page",
    ).toBeTruthy();
    const about = screen.getByRole("region", { name: "About this persona" });
    const fact = (label: string) => within(about).getByText(label).nextElementSibling?.textContent;
    expect(
      screen.getAllByText("20 to 80 person B2B software companies"),
      "where they work, said once, under the name",
    ).toHaveLength(1);
    expect(within(about).queryByText("Where they work"), "and not again among the facts").toBeNull();
    expect(screen.getByText("Owns the roadmap."), "their description, in full, under the name").toBeTruthy();
    expect(fact("Part in the purchase"), "the buying role with what it means").toBe(
      "Evaluator · compares the options and recommends one",
    );
    expect(fact("Default committee weight"), "and their starting committee authoring priority").toBe(
      "3 · high priority",
    );
    expect(document.title, "the browser tab names the persona").toContain("Head of Product · Persona");
  });

  it("says their part in the purchase once, among the facts with what it means", async () => {
    await renderPersona(personaDetail({ buying_role: "evaluator" }));
    expect(screen.getAllByText(/Evaluator/), "only in the facts, not also under the name").toHaveLength(1);
  });

  it("links back to the project's personas", async () => {
    await renderPersona(personaDetail());
    expect(
      within(screen.getByRole("navigation", { name: "Breadcrumb" }))
        .getByRole("link", { name: "Personas" })
        .getAttribute("href"),
      "the way back to the list",
    ).toBe("/p/proj_1/personas");
  });

  it("explains what research does and how long it takes, and offers the button", async () => {
    await renderPersona(personaDetail());
    const section = screen.getByRole("tabpanel");
    expect(within(section).getByText("Not researched yet"), "the empty state, on the Overview").toBeTruthy();
    expect(section.textContent, "what research does").toContain(
      "Research searches the web for what people in this role say about their work",
    );
    expect(section.textContent, "and how long it takes").toContain("It takes about a minute");
    expect(priceButton().disabled, "the price of the first run can be asked for").toBe(false);
    expect(screen.getByText("Not researched"), "the header says where the research stands").toBeTruthy();
    expect(screen.queryByRole("region", { name: /^Pains/ }), "there are no findings to show").toBeNull();
  });

  it("starts research only once its quoted price is confirmed, then shows the run's progress", async () => {
    let shown = personaDetail();
    const { user, api } = await renderPersona(shown, {
      [PERSONA]: () => json(shown),
      [START]: () => {
        const job = researchJob({ state: "queued", done: 0, started_at: null, finished_at: null });
        shown = personaDetail({ research_job: job });
        return json(job, 201);
      },
    });
    await user.click(priceButton());
    const confirm = await screen.findByRole("button", { name: "Confirm · 6 credits" });
    expect(api.sent("POST", QUOTE_PATH)[0].body, "the price asked for is this persona's research").toEqual({
      pricing_target: { kind: "persona_research", persona_id: "pers_1" },
    });
    expect(api.sent("POST", RESEARCH_PATH), "nothing starts before the price is accepted").toHaveLength(0);
    await user.click(confirm);
    expect(
      await screen.findByRole("region", { name: "Waiting to start" }),
      "the new run's progress is on the page",
    ).toBeTruthy();
    expect(screen.queryByText("Not researched yet"), "in place of the explanation").toBeNull();
    expect(busyButton().disabled, "and no second run can be started while it works").toBe(true);
    expect(api.sent("POST", RESEARCH_PATH), "exactly one run was asked for, with the quote accepted").toHaveLength(1);
    await waitFor(() =>
      expect(api.sent("GET", PERSONA_PATH), "the persona was asked for again after the start").toHaveLength(2),
    );
  });

  it("starts nothing when the workspace cannot afford the research, and links to its balance", async () => {
    const { user, api } = await renderPersona(personaDetail(), {
      [QUOTE]: () => json({ id: "quote_1", maximum_credits: "6", shortfall_credits: "4", workspace_id: "workspace_1" }),
    });
    await user.click(priceButton());
    expect(await screen.findByText("6 credits required · 4 more needed."), "the shortfall is stated").toBeTruthy();
    expect(screen.getByRole("link", { name: "View workspace balance" }).getAttribute("href")).toBe(
      "/w/workspace_1/billing",
    );
    expect(screen.queryByRole("button", { name: /^Confirm/ }), "nothing to confirm").toBeNull();
    expect(api.sent("POST", RESEARCH_PATH), "no run was asked for").toHaveLength(0);
  });
});

describe("PersonaDetailScreen while research works", () => {
  it("shows the run's stage, the step it is on and a progress bar, and disables the button", async () => {
    await renderPersona(personaDetail({ research_job: running() }));
    const progress = screen.getByRole("region", { name: "Research in progress" });
    expect(within(progress).getByRole("status").textContent, "the stage is said in the server's words").toBe(
      "Checking the sources",
    );
    const bar = within(progress).getByRole<HTMLProgressElement>("progressbar", { name: "Research progress" });
    expect([bar.value, bar.max], "one of two steps is finished").toEqual([1, 2]);
    expect(progress.textContent, "the step being worked on").toContain("Step 2 of 2.");
    expect(busyButton().disabled, "a second run cannot be started").toBe(true);
    expect(screen.queryByRole("button", { name: "Get research price" }), "nor priced").toBeNull();
    expect(screen.getByText("Researching…"), "the header says research is under way").toBeTruthy();
    expect(screen.queryByText("Not researched yet"), "the progress stands in for the explanation").toBeNull();
  });

  it("says a queued run is waiting to start", async () => {
    await renderPersona(
      personaDetail({ research_job: researchJob({ state: "queued", done: 0, started_at: null, finished_at: null }) }),
    );
    const progress = screen.getByRole("region", { name: "Waiting to start" });
    expect(within(progress).getByRole("status").textContent, "with words in place of a stage").toBe(
      "The research is in the queue.",
    );
    expect(busyButton().disabled, "the button waits with it").toBe(true);
  });

  it("keeps an earlier run's findings on the page while a new run works", async () => {
    await renderPersona(researchedPersona({ research_job: running() }));
    expect(screen.getByRole("progressbar"), "the new run's progress").toBeTruthy();
    expect(screen.getByRole("region", { name: /^Pains/ }), "above the findings there already were").toBeTruthy();
    expect(busyButton().textContent, "the button names another run").toBe("Research again");
    expect(busyButton().disabled, "but not while this one works").toBe(true);
  });

  it("follows the project's event stream for its progress", async () => {
    const { api } = await renderPersona(personaDetail({ research_job: running() }));
    await waitFor(() =>
      expect(api.sent("GET", "/api/projects/proj_1/events"), "the stream of this project was opened").toHaveLength(1),
    );
  });

  it("asks again every few seconds while the stream is not working, and shows the findings when the run ends", async () => {
    // Time is faked but still passes, so the screen's own waits (and the test's) run as usual.
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let answers = 0;
    const { api } = await renderPersona(personaDetail({ research_job: running() }), {
      [PERSONA]: () => json(++answers === 1 ? personaDetail({ research_job: running() }) : researchedPersona()),
    });
    expect(api.sent("GET", PERSONA_PATH), "asked once on opening").toHaveLength(1);
    await vi.advanceTimersByTimeAsync(3100);
    expect(await screen.findByRole("region", { name: /^Pains/ }), "the findings replaced the progress").toBeTruthy();
    expect(screen.queryByRole("progressbar"), "and the progress bar is gone").toBeNull();
    expect(priceButton().disabled, "another run can be priced").toBe(false);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(api.sent("GET", PERSONA_PATH), "a persona not being researched is not asked for again").toHaveLength(2);
  });
});

describe("PersonaDetailScreen for research that failed", () => {
  it("shows the run's error and leaves the button ready to try again", async () => {
    let shown = personaDetail({ research_job: failed() });
    const { user, api } = await renderPersona(shown, {
      [PERSONA]: () => json(shown),
      [START]: () => {
        shown = personaDetail({ research_job: running() });
        return json(running(), 201);
      },
    });
    const alert = screen.getByRole("alert");
    expect(alert.textContent, "the reason is given in the server's words").toContain(
      "The model could not be reached. Try again.",
    );
    expect(screen.queryByRole("progressbar"), "a failed run is not in progress").toBeNull();
    expect(screen.getByText("Research failed"), "the header says so too").toBeTruthy();
    expect(priceButton().disabled, "the button is available").toBe(false);

    await startResearch(user);
    expect(await screen.findByRole("progressbar"), "confirming its price starts a new run").toBeTruthy();
    expect(screen.queryByRole("alert"), "whose progress replaces the old failure").toBeNull();
    expect(api.sent("POST", RESEARCH_PATH), "one new run was asked for").toHaveLength(1);
  });

  it("keeps an earlier run's findings visible under the failure", async () => {
    await renderPersona(researchedPersona({ research_job: failed() }));
    expect(screen.getByRole("alert").textContent, "the failure says what the findings are").toContain(
      "The findings below are from an earlier run.",
    );
    expect(
      screen.getByRole("region", { name: /^Pains/ }).textContent,
      "and the older research is still there",
    ).toContain("Dashboards get built and then nobody acts on them.");
    expect(priceButton(), "with the button to try again").toBeTruthy();
  });
});

describe("PersonaDetailScreen for a researched persona", () => {
  it("shows when it was researched, the role summary and the findings by kind with their sources", async () => {
    await renderPersona(researchedPersona());
    expect(document.body.textContent, "the header says when the research was written, and how much it holds").toMatch(
      /Researched \d+ Mar 2026, \d\d:\d\d · 3 findings from 3 sources/,
    );
    expect(screen.getByRole("region", { name: "Their role" }).textContent, "the role summary").toContain(
      "Owns the roadmap and reports product health to the founders.",
    );
    for (const [title, statement] of [
      [/^Pains/, "Dashboards get built and then nobody acts on them."],
      [/^Triggers/, "A board meeting is coming and the founders want adoption numbers."],
      [/^Objections/, "Pricing that starts cheap and climbs with usage."],
    ] as const) {
      const findings = screen.getByRole("region", { name: title });
      expect(findings.textContent, `${title.source}: its claim`).toContain(statement);
      expect(within(findings).getByRole("list", { name: "Sources" }), "with the claim's source chips").toBeTruthy();
    }
    expect(screen.getByText("Researched 8 Mar 2026"), "the header gives the date").toBeTruthy();
    expect(priceButton(), "another run can be priced").toBeTruthy();
    expect(screen.queryByText("Not researched yet"), "and there is no empty state").toBeNull();
  });

  it("keeps the claims no source was found for apart from the findings", async () => {
    const { user } = await renderPersona(researchedPersona());
    const guess = "Engineers resent every hour spent on tracking code.";
    expect(document.body.textContent, "never on the Overview's cards").not.toContain(guess);
    await user.click(screen.getByRole("tab", { name: "Research" }));
    expect(
      screen.getByRole("list", { name: "Pains found" }).textContent,
      "never among the findings, though it is a pain by kind",
    ).not.toContain(guess);
    await user.click(screen.getByRole("button", { name: "Unsupported guesses (1)" }));
    const pains = screen.getByRole("region", { name: /^Pains/ });
    expect(pains.textContent, "but behind its section's own disclosure").toContain(guess);
    expect(pains.textContent, "with the line that says they are guesses").toContain(
      "No source was found for these, so they are guesses to check",
    );
  });

  it("lists the sources and offers the searches that were run", async () => {
    const { user } = await renderPersona(researchedPersona());
    await user.click(screen.getByRole("tab", { name: "Sources" }));
    expect(
      within(screen.getByRole("region", { name: /^Sources/ })).getAllByRole("listitem"),
      "one row per source",
    ).toHaveLength(3);
    expect(
      screen.getByRole("button", { name: "Web searches run (2)" }).getAttribute("aria-expanded"),
      "the searches are there, closed until asked for",
    ).toBe("false");
  });

  it("shows the server's sentence beside the button when research is refused, and starts nothing", async () => {
    const { user, api } = await renderPersona(researchedPersona(), {
      [START]: () => failure(409, "This workspace has used today's research runs. Try again tomorrow."),
    });
    await startResearch(user);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent, "the refusal is shown as the server worded it").toBe(
      "This workspace has used today's research runs. Try again tomorrow.",
    );
    expect(screen.queryByRole("progressbar"), "no run was started").toBeNull();
    expect(priceButton().disabled, "a new price can be asked for").toBe(false);
    expect(screen.getByRole("region", { name: /^Pains/ }), "and the findings are untouched").toBeTruthy();
    expect(api.sent("POST", RESEARCH_PATH), "one request was made").toHaveLength(1);
  });

  it("shows the run already under way when a start is refused because the screen was out of date", async () => {
    let shown = personaDetail();
    const { user } = await renderPersona(shown, {
      [PERSONA]: () => json(shown),
      [START]: () => {
        // Someone else started a run a moment ago: the server refuses, and the persona now carries that run.
        shown = personaDetail({ research_job: running() });
        return failure(409, "This persona is already being researched.");
      },
    });
    await startResearch(user);
    // The refusal is shown by the button until the persona, asked for again, shows the run under way in its place.
    expect(await screen.findByRole("progressbar"), "the persona was asked for again, showing that run").toBeTruthy();
    expect(busyButton().disabled, "so the button is disabled").toBe(true);
  });
});

describe("PersonaDetailScreen for a persona that cannot be opened", () => {
  it("shows why, with the way back to the personas", async () => {
    fakeApi({ [PERSONA]: () => failure(404, "That persona was not found.") });
    await renderScreens(personasScreens, "/p/proj_1/personas/pers_1");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent, "the server's reason is shown").toContain("That persona was not found.");
    expect(screen.queryByRole("region"), "nothing of a persona is drawn").toBeNull();
    expect(screen.getByRole("link", { name: "All personas" }).getAttribute("href"), "the list is one click away").toBe(
      "/p/proj_1/personas",
    );
  });

  it("loads the persona on retry", async () => {
    let attempts = 0;
    fakeApi({
      [PERSONA]: () => (++attempts === 1 ? failure(500, "The server could not answer.") : json(personaDetail())),
    });
    const { user } = await renderScreens(personasScreens, "/p/proj_1/personas/pers_1");
    await user.click(await screen.findByRole("button", { name: "Try again" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Jim the Head of Product" }),
      "the retry asked again and showed the persona",
    ).toBeTruthy();
  });
});

describe("PersonaDetailScreen as a profile", () => {
  it("shows the persona as the profile, its research in tabs, with the research button in the header", async () => {
    await renderPersona(researchedPersona());
    expect(
      (await screen.findAllByRole("tab")).map((tab) => tab.textContent),
      "the profile's areas as tabs, with the project page's Scorecards last",
    ).toEqual(["Overview", "Research", "Sources", "Research settings", "Scorecards"]);
    expect(
      screen.getAllByRole("article").map((card) => within(card).getByRole("heading").textContent),
      "the Overview has a card for each section the research was asked for",
    ).toEqual(["Pains 1", "Triggers 1", "Objections 1"]);
    expect(priceButton(), "the research button sits in the header").toBeTruthy();
  });
});

describe("PersonaDetailScreen's Research settings tab", () => {
  it("shows the saved modules and starts background research with the changed selection after confirmation", async () => {
    let shown = researchedPersona();
    const { user, api } = await renderPersona(shown, {
      [PERSONA]: () => json(shown),
      [START]: () => {
        shown = { ...shown, research_modules: ["role", "pains", "triggers", "tools"], research_job: running() };
        return json(shown.research_job, 201);
      },
    });
    await user.click(screen.getByRole("tab", { name: "Research settings" }));
    const tab = within(screen.getByRole("tabpanel"));
    const role = tab.getByRole<HTMLInputElement>("checkbox", { name: "Role" });
    expect(role.checked && role.disabled).toBe(true);
    const tools = tab.getByRole<HTMLInputElement>("checkbox", { name: "Tools & workflow" });
    const objections = tab.getByRole<HTMLInputElement>("checkbox", { name: "Objections" });
    expect(tools.checked).toBe(false);
    expect(objections.checked).toBe(true);
    await user.click(tools);
    await user.click(objections);
    await user.click(tab.getByRole("button", { name: "Review price and save" }));
    expect(api.sent("POST", RESEARCH_PATH)).toHaveLength(0);
    await user.click(await tab.findByRole("button", { name: "Save and research · 6 credits" }));
    expect(await screen.findByRole("region", { name: "Research in progress" })).toBeTruthy();
    expect(api.sent("POST", RESEARCH_PATH)[0].body).toEqual({
      research_modules: ["role", "pains", "triggers", "tools"],
    });
    expect(
      within(screen.getByRole("tabpanel")).getByRole<HTMLInputElement>("checkbox", { name: "Tools & workflow" })
        .checked,
    ).toBe(true);
  });

  it("keeps the draft editable after a refused save", async () => {
    let refuse!: (response: Response) => void;
    const pending = new Promise<Response>((resolve) => {
      refuse = resolve;
    });
    const { user } = await renderPersona(researchedPersona(), { [START]: () => pending });
    await user.click(screen.getByRole("tab", { name: "Research settings" }));
    const tab = within(screen.getByRole("tabpanel"));
    const tools = tab.getByRole<HTMLInputElement>("checkbox", { name: "Tools & workflow" });
    await user.click(tools);
    await user.click(tab.getByRole("button", { name: "Review price and save" }));
    await user.click(await tab.findByRole("button", { name: "Save and research · 6 credits" }));
    expect(tools.disabled, "editing waits for the save to return").toBe(true);
    refuse(failure(409, "This quote expired. Refresh the quote."));
    expect((await tab.findByRole("alert")).textContent).toBe("This quote expired. Refresh the quote.");
    expect(tools.checked && !tools.disabled, "the draft is available to price again").toBe(true);
  });
});

describe("PersonaDetailScreen's Scorecards tab", () => {
  const SCORECARDS = "GET /api/projects/proj_1/scorecards?persona=pers_1";
  /** A current card: judged by the whole panel unless the test says otherwise. */
  const card = (overrides: Record<string, unknown> = {}) => ({
    id: "card_1",
    scorecard_id: "scl_1",
    scorecard_revision_id: overrides.id ?? "card_1",
    revision_number: 3,
    name: "Pricing page review",
    description: "Whether the pricing page answers a buyer's questions.",
    authoring_source: { kind: "personas", persona_ids: ["pers_1"] },
    source_personas: [{ persona_id: "pers_1", name: "Head of Product", color: "coral", character: null }],
    origin: "template",
    template: null,
    version: 3,
    criteria_count: 6,
    archived: false,
    created_at: "2026-12-07T10:00:00Z",
    ...overrides,
  });
  /** Open the persona at its Scorecards tab with `cards` as its scorecards. */
  async function openScorecards(cards: unknown[]) {
    const rendered = await renderPersona(researchedPersona(), { [SCORECARDS]: () => json(cards) });
    await rendered.user.click(await screen.findByRole("tab", { name: "Scorecards" }));
    return rendered;
  }

  it("lists the scorecards this persona judges with, each linked, saying who judges and how big it is", async () => {
    await openScorecards([
      card(),
      card({
        id: "card_2",
        name: "Onboarding emails",
        description: null,
        authoring_source: { kind: "personas", persona_ids: ["pers_1"] },
        source_personas: [{ persona_id: "pers_1", name: "Head of Product", color: "coral", character: null }],
        version: 1,
        criteria_count: 1,
      }),
    ]);
    const rows = (await screen.findAllByRole("listitem")).filter((li) => li.closest("[data-scorecards]"));
    expect(
      rows.map((li) => within(li).getByRole("link").getAttribute("href")),
      "each card links to its own page",
    ).toEqual(["/p/proj_1/scorecards/card_1", "/p/proj_1/scorecards/card_2"]);
    expect(rows[0].textContent, "the first names its source").toContain("Based onHead of Product");
    expect(rows[0].textContent, "its version, size and last change").toContain(
      "Version 3 · 6 criteria · Updated 7 Dec 2026",
    );
    expect(rows[1].textContent, "the second names its chosen judges").toContain("Head of Product");
    expect(rows[1].textContent, "and counts one criterion in the singular").toContain("1 criterion");
  });

  it("says when the persona judges with no scorecard yet", async () => {
    await openScorecards([]);
    expect(await screen.findByText("No scorecards yet"), "an empty list explains itself").toBeTruthy();
  });

  it("offers New scorecard for this persona, in the header and on the tab", async () => {
    await openScorecards([]);
    const links = await screen.findAllByRole("link", { name: "New scorecard" });
    expect(
      links.map((link) => link.getAttribute("href")),
      "in the header and on the tab, opening the wizard with this persona chosen",
    ).toEqual(["/p/proj_1/scorecards/new/start?persona=pers_1", "/p/proj_1/scorecards/new/start?persona=pers_1"]);
    expect(screen.queryByRole("button", { name: "View scorecard" }), "the old one-card button is gone").toBeNull();
  });
});

describe("PersonaDetailScreen before research", () => {
  it("keeps the persona's scorecards a tab away, beside the Overview that explains research", async () => {
    await renderPersona(personaDetail());
    expect(
      (await screen.findAllByRole("tab")).map((tab) => tab.textContent),
      "no Research or Sources tab with nothing in them",
    ).toEqual(["Overview", "Research settings", "Scorecards"]);
    expect(screen.getByText("Not researched yet"), "the Overview explains research").toBeTruthy();
  });
});
