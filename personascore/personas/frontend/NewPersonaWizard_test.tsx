// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The persona creation wizard through its routes (`/p/:project/personas/new/:step`): the first step's choice of a
 * persona or a committee, walking the persona's steps to a
 * persona being created and researched at a quoted price, what each step refuses to go on without, a draft surviving a reload,
 * starting from a suggestion or from the directory, and the server's refusal shown on Review. The API is a fake
 * that records what was sent (api_testing.ts).
 */
import { screen, waitFor, within } from "@testing-library/react";
import { Link } from "react-router";
import { afterEach, describe, expect, it } from "vitest";
import { keys } from "@/general/frontend/backend_api/client";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import type { DirectoryEntry, PersonaSuggestionSetOut } from "@/general/frontend/backend_api/types";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { draftKey, NewPersonaWizard } from "./NewPersonaWizard";
import { persona, researchJob } from "./personas_testing";
import { personasScreens } from "./screens";

const WIZARD = "POST /api/projects/proj_1/personas/wizard";
const SUGGESTIONS = "GET /api/projects/proj_1/personas/suggestions";
const DIRECTORY = "GET /api/persona-directory";
const IMPORT = /^\/api\/projects\/proj_1\/personas\/import\/lst_1\?snapshot_version=v7&request_id=/;

const QUOTE = "POST /api/projects/proj_1/billing/quote";
/** The server's price for the research: six credits, all affordable. */
const QUOTED = () => json({ id: "quote_1", maximum_credits: "6", shortfall_credits: "0", workspace_id: "workspace_1" });

/**
 * Open the wizard at `step` and wait for its step strip. By default that is Start, with a persona already chosen on
 * the first step; give `"kind"` for a first visit, where nothing is chosen yet.
 */
async function open(step = "start") {
  if (step !== "kind" && !sessionStorage.getItem(draftKey("proj_1")))
    sessionStorage.setItem(draftKey("proj_1"), JSON.stringify({ kind: "persona" }));
  const rendered = await renderScreens(personasScreens, `/p/proj_1/personas/new${step === "kind" ? "" : `/${step}`}`);
  await screen.findByRole("navigation", { name: "New persona steps" });
  return rendered;
}

/** Click each named checkbox in turn, as a user unticking sections one after another would. */
async function untick(user: { click: (e: Element) => Promise<void> }, names: string[]) {
  for (const name of names) {
    // One after another on purpose: each click re-renders the list the next one is found in.
    // oxlint-disable-next-line no-await-in-loop -- each click must land before the next row is found
    await user.click(screen.getByRole("checkbox", { name }));
  }
}
const next = () => screen.getByRole("button", { name: "Next" });

afterEach(() => sessionStorage.clear());

describe("NewPersonaWizard", () => {
  it("asks first whether to add a persona or a committee, and a persona carries on to Start", async () => {
    fakeApi({});
    const { user, address } = await open("kind");
    expect(screen.getByRole("heading", { level: 1, name: "New persona or committee" })).toBeTruthy();
    expect(screen.getByRole("radiogroup", { name: "What do you want to add?" })).toBeTruthy();
    expect(next().hasAttribute("disabled") || next().getAttribute("aria-disabled") === "true").toBe(true);
    await user.click(screen.getByRole("radio", { name: "A persona" }));
    await user.click(next());
    expect(address()).toBe("/p/proj_1/personas/new/start");
    expect(screen.getByRole("heading", { level: 1, name: "New persona" })).toBeTruthy();
    expect(screen.getByRole("radio", { name: "Start from scratch" })).toBeTruthy();
    await user.click(screen.getByRole("link", { name: "Back" }));
    expect(address()).toBe("/p/proj_1/personas/new/kind");
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "A persona" }).checked, "the answer is kept").toBe(true);
  });

  it("opens the committee form when a committee is chosen on the first step", async () => {
    fakeApi({ "GET /api/projects/proj_1/personas": () => json([persona()]), [DIRECTORY]: () => json({ entries: [] }) });
    const { user, address } = await open("kind");
    await user.click(screen.getByRole("radio", { name: "A committee" }));
    const strip = screen.getByRole("navigation", { name: "New persona steps" });
    expect(within(strip).queryByText("Who they are"), "a persona's steps are not promised to a committee").toBeNull();
    await user.click(next());
    expect(address()).toBe("/p/proj_1/personas/committees/new");
  });

  it("walks from a blank start to a persona created with the chosen sections and opens its page", async () => {
    const api = fakeApi({ [QUOTE]: QUOTED, [WIZARD]: () => json(persona({ id: "per_new" }), 201) });
    const { user, address } = await open();
    expect(screen.getByRole("navigation", { name: "New persona steps" })).toBeTruthy();
    expect(next().hasAttribute("disabled") || next().getAttribute("aria-disabled") === "true").toBe(true);

    await user.click(screen.getByRole("radio", { name: "Start from scratch" }));
    await user.click(next());
    expect(address()).toBe("/p/proj_1/personas/new/who");
    await user.type(screen.getByRole("textbox", { name: /Job title/ }), " Head of Product ");
    await user.type(screen.getByRole("textbox", { name: /Where they work/ }), "B2B software");
    await user.click(next());

    const evaluator = screen.getByRole("radio", { name: "Evaluator" });
    expect(
      evaluator.getAttribute("aria-describedby") && screen.getByText("Compares the options and recommends one"),
    ).toBeTruthy();
    await user.click(evaluator);
    await user.click(screen.getByRole("radio", { name: "3" }));
    await user.click(next());

    await untick(user, ["Triggers", "Objections", "Demographics", "Psychographics", "Buying behaviour"]);
    await user.click(next());

    expect(address()).toBe("/p/proj_1/personas/new/review");
    expect(screen.getByText(/Pains, Tools & workflow/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Create and research" }));
    const confirm = await screen.findByRole("button", { name: "Confirm · 6 credits" });
    expect(
      api.sent("POST", "/api/projects/proj_1/personas/wizard"),
      "nothing is created before the price is accepted",
    ).toHaveLength(0);
    await user.click(confirm);
    await waitFor(() => expect(address()).toBe("/p/proj_1/personas/per_new"));
    const [sent] = api.sent("POST", "/api/projects/proj_1/personas/wizard");
    expect(sent.body).toMatchObject({
      name: "Head of Product",
      segment: "B2B software",
      buying_role: "evaluator",
      default_committee_weight: 3,
      research_modules: ["role", "pains", "tools"],
      quote_id: "quote_1",
    });
    expect(sessionStorage.getItem(draftKey("proj_1")), "a finished draft is forgotten").toBeNull();
  });

  it("moves focus into the next step, so a keyboard user carries on where they were", async () => {
    fakeApi({});
    const { user } = await open();
    await user.click(screen.getByRole("radio", { name: "Start from scratch" }));
    await user.click(next());
    // A step that focuses its own first field keeps that focus.
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("textbox", { name: /Job title/ })));
    await user.paste("Head of Product");
    await user.click(next());
    await screen.findByRole("radio", { name: "Evaluator" });
    await waitFor(() => expect(document.activeElement).toBe(screen.getAllByRole("radio")[0]));
  });

  it("will not go on without a job title or with no section besides the role", async () => {
    fakeApi({});
    sessionStorage.setItem(draftKey("proj_1"), JSON.stringify({ kind: "persona", start: "scratch" }));
    const { user } = await open("who");
    expect(next().getAttribute("aria-disabled") === "true" || next().hasAttribute("disabled")).toBe(true);
    await user.type(screen.getByRole("textbox", { name: /Job title/ }), "CFO");
    await user.click(next());
    await user.click(next());
    const role = screen.getByRole<HTMLInputElement>("checkbox", { name: /Role/ });
    expect(role.checked && role.disabled, "the role is always researched").toBe(true);
    await untick(user, [
      "Pains",
      "Triggers",
      "Objections",
      "Demographics",
      "Psychographics",
      "Tools & workflow",
      "Buying behaviour",
    ]);
    expect(screen.getByText("Choose at least one section besides the role.")).toBeTruthy();
    expect(next().getAttribute("aria-disabled") === "true" || next().hasAttribute("disabled")).toBe(true);
  });

  it("keeps the draft across a reload and sends a step opened too early back to the first unanswered one", async () => {
    fakeApi({});
    const first = await open();
    await first.user.click(screen.getByRole("radio", { name: "Start from scratch" }));
    await first.user.click(next());
    await first.user.type(screen.getByRole("textbox", { name: /Job title/ }), "Head of Sales");
    first.unmount();

    const again = await open("who");
    expect(screen.getByRole<HTMLInputElement>("textbox", { name: /Job title/ }).value).toBe("Head of Sales");
    again.unmount();
    sessionStorage.clear();
    const early = await open("review");
    expect(early.address()).toBe("/p/proj_1/personas/new/start");
    early.unmount();
    sessionStorage.clear();
    const unchosen = await renderScreens(personasScreens, "/p/proj_1/personas/new/who");
    await screen.findByRole("navigation", { name: "New persona steps" });
    expect(unchosen.address(), "persona or committee comes before everything else").toBe("/p/proj_1/personas/new/kind");
  });

  it("opens each project's own draft when switching between wizards", async () => {
    sessionStorage.setItem(
      draftKey("proj_1"),
      JSON.stringify({ kind: "persona", start: "scratch", name: "Head of Sales" }),
    );
    sessionStorage.setItem(
      draftKey("proj_2"),
      JSON.stringify({ kind: "persona", start: "scratch", name: "Security lead" }),
    );
    const { user } = renderWithProviders(
      <>
        <NewPersonaWizard />
        <Link to="/p/proj_2/personas/new/who">Other project&apos;s draft</Link>
      </>,
      { path: "/p/proj_1/personas/new/who", route: "/p/:project/personas/new/:step?" },
    );
    expect(screen.getByRole<HTMLInputElement>("textbox", { name: /Job title/ }).value).toBe("Head of Sales");
    await user.click(screen.getByRole("link", { name: "Other project's draft" }));
    expect(screen.getByRole<HTMLInputElement>("textbox", { name: /Job title/ }).value).toBe("Security lead");
    expect(sessionStorage.getItem(draftKey("proj_1"))).toContain("Head of Sales");
    expect(sessionStorage.getItem(draftKey("proj_2"))).toContain("Security lead");
  });

  it("shows live suggestion progress while an earlier suggestion stays available", async () => {
    fakeApi({
      [SUGGESTIONS]: () =>
        json({
          job: researchJob({ state: "running", stage: "Reading the brief" }),
          suggestions: [{ id: "suggestion_1", name: "Buyer", reason: "Chooses the product" }],
        }),
    });
    const { user } = await open();
    await user.click(screen.getByRole("radio", { name: /Suggest personas/ }));
    expect(await screen.findByText("Reading the brief")).toBeTruthy();
    expect(screen.getByRole("radio", { name: "Buyer" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Suggest again" })).toBeNull();
  });

  it("tracks an accepted suggestion job through failure and retry", async () => {
    const queued = researchJob({ state: "queued", total: 0, stage: "", error: null });
    let suggestions: PersonaSuggestionSetOut = { id: null, job: null, created_at: null, suggestions: [] };
    const server = fakeApi({
      [SUGGESTIONS]: () => json(suggestions),
      "POST /api/projects/proj_1/personas/suggestions": () => {
        suggestions = { ...suggestions, job: queued };
        return json(queued);
      },
    });
    const { user, queryClient } = await open();
    await user.click(screen.getByRole("radio", { name: /Suggest personas/ }));
    await user.click(await screen.findByRole("button", { name: "Suggest personas" }));
    expect(await screen.findByRole("heading", { name: "Waiting to start" })).toBeTruthy();
    expect(screen.getByRole("progressbar").hasAttribute("value")).toBe(false);
    suggestions = { ...suggestions, job: { ...queued, state: "failed", error: "Generation failed." } };
    await queryClient.invalidateQueries({ queryKey: keys.personaSuggestions("proj_1") });
    expect(await screen.findByText("Generation failed.")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Retry suggestions" }));
    expect(await screen.findByRole("heading", { name: "Waiting to start" })).toBeTruthy();
    expect(server.sent("POST", "/api/projects/proj_1/personas/suggestions")).toHaveLength(2);
  });

  it("fills the next steps from a suggested persona the user chooses", async () => {
    const suggestions: PersonaSuggestionSetOut = {
      id: "sug_1",
      job: null,
      created_at: "2026-12-08T10:00:00Z",
      suggestions: [
        {
          id: "suggestion_1",
          name: "Head of Customer Success",
          segment: "SaaS with 50 to 500 customers",
          description: "Answers for churn.",
          buying_role: "influencer",
          weight: 3,
          reason: "Feels churn first.",
        },
      ],
    };
    fakeApi({ [SUGGESTIONS]: () => json(suggestions) });
    const { user } = await open();
    await user.click(screen.getByRole("radio", { name: /Suggest personas/ }));
    await user.click(await screen.findByRole("radio", { name: "Head of Customer Success" }));
    await user.click(next());
    expect(screen.getByRole<HTMLInputElement>("textbox", { name: /Job title/ }).value).toBe("Head of Customer Success");
    await user.click(next());
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "Influencer" }).checked).toBe(true);
  });

  it("copies a directory persona from Review without starting research", async () => {
    const entry = {
      id: "lst_1",
      snapshot_version: "v7",
      name: "Security lead",
      segment: "Fintech",
      buying_role: "gatekeeper",
    } as DirectoryEntry;
    const api = fakeApi({ [DIRECTORY]: () => json({ entries: [entry], reviewer: false }) });
    const { user, address } = await open();
    await user.click(screen.getByRole("radio", { name: /Start from the directory/ }));
    await user.click(await screen.findByRole("radio", { name: "Security lead" }));
    await user.click(next());
    expect(address()).toBe("/p/proj_1/personas/new/review");
    expect(screen.queryByRole("button", { name: "Create and research" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Add this persona" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST" && IMPORT.test(c.path))).toBe(true));
  });

  it("shows the server's refusal on Review and keeps the draft", async () => {
    fakeApi({
      [QUOTE]: QUOTED,
      [WIZARD]: () => failure(409, "This project already has 12 personas, the most it can hold."),
    });
    sessionStorage.setItem(draftKey("proj_1"), JSON.stringify({ kind: "persona", start: "scratch", name: "CFO" }));
    const { user } = await open("review");
    await user.click(screen.getByRole("button", { name: "Create and research" }));
    await user.click(await screen.findByRole("button", { name: "Confirm · 6 credits" }));
    expect((await screen.findByRole("alert")).textContent).toContain("12 personas");
    expect(sessionStorage.getItem(draftKey("proj_1"))).toContain("CFO");
  });

  it("goes back to a step from its Edit link on Review", async () => {
    fakeApi({});
    sessionStorage.setItem(draftKey("proj_1"), JSON.stringify({ kind: "persona", start: "scratch", name: "CFO" }));
    const { user, address } = await open("review");
    // Each pencil names the answer it edits, so three of them on one screen can be told apart without seeing them.
    expect(screen.getByRole("link", { name: "Edit research" })).toBeTruthy();
    const edit = screen.getByRole("link", { name: "Edit job title" });
    expect(edit.textContent, "drawn as a pencil, not as the word").toBe("");
    await user.click(edit);
    expect(address()).toBe("/p/proj_1/personas/new/who");
    const strip = screen.getByRole("navigation", { name: "New persona steps" });
    expect(
      within(strip).getByRole("link", { name: /What to research/ }),
      "later answered steps stay linked",
    ).toBeTruthy();
  });
});
