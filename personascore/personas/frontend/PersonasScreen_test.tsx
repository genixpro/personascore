// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The personas screen through its route (`/p/:project/personas`): what it lists, where each persona's research
 * stands, the way into a persona's own page, what it shows when there is nothing to list or the list fails, "Add
 * persona" opening the creation wizard, and removing a persona behind a confirmation. The API is a fake that records
 * what was sent (api_testing.ts); the project's event stream is left unanswered, as while a connection is being made.
 */
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { failure, fakeApi as fakeServer, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { persona, researchJob } from "./personas_testing";
import { personasScreens } from "./screens";

const LIST = "GET /api/projects/proj_1/personas";
const PERSONAS = "/api/projects/proj_1/personas";

/**
 * The fake API with `answers`, plus no committees and an empty shared directory: the screen always lists both
 * beside the project's own personas (Committees_test.tsx and PersonaLibrary_test.tsx cover them), and these tests
 * are about the project's own.
 */
const fakeApi = (answers: Parameters<typeof fakeServer>[0]) =>
  fakeServer({
    "GET /api/projects/proj_1/committees": () => json([]),
    "GET /api/persona-directory": () => json({ reviewer: false, entries: [] }),
    ...answers,
  });

/** Open the personas of `proj_1`. */
const renderPersonas = () => renderScreens(personasScreens, "/p/proj_1/personas");

/** The collection's personas and committees: every item after the dashed one that adds to it. */
const entriesOf = (roster: HTMLElement) => within(roster).getAllByRole("listitem").slice(1);

/** Visible research feedback in roster order. */
function researchOf(roster: HTMLElement) {
  return entriesOf(roster).map(
    (card) => within(card).getByText(/^(Not researched|Researching…|Researched |Research failed)/).textContent,
  );
}

afterEach(() => {
  vi.useRealTimers();
  // The chosen view is remembered in the browser; each test starts from a first visit.
  localStorage.clear();
});

describe("PersonasScreen", () => {
  it("lists the personas with where they work, their part in the purchase and their weight", async () => {
    localStorage.setItem("personascore-personas-view", "list");
    fakeApi({
      [LIST]: () =>
        json([
          persona({
            id: "pers_1",
            name: "Head of Product",
            description: "",
            buying_role: "evaluator",
            default_committee_weight: 3,
          }),
          persona({
            id: "pers_2",
            name: "CFO",
            segment: "",
            description: "",
            buying_role: "budget_owner",
            default_committee_weight: 0,
          }),
        ]),
    });
    await renderPersonas();
    const table = await screen.findByRole("list", { name: "Personas" });
    const [second, first] = entriesOf(table);
    expect(within(first).getByRole("link", { name: "Head of Product" })).toBeTruthy();
    expect(within(first).getByRole("presentation").getAttribute("src")).toBe("data:image/webp;base64,V0VCUA==");
    expect(within(first).getByText("20 to 80 person B2B software companies")).toBeTruthy();
    expect(within(first).getByText("Evaluator · Default committee weight 3 · high priority")).toBeTruthy();
    expect(within(second).getByText("CFO")).toBeTruthy();
    expect(within(second).getByText("Where they work · Not set")).toBeTruthy();
    expect(within(second).getByText("Budget owner · Default committee weight 0 · no priority")).toBeTruthy();
    expect(document.title, "the browser tab names the screen").toContain("Personas");
  });

  it("says where each persona's research stands: not started, under way, done on a date, or failed", async () => {
    localStorage.setItem("personascore-personas-view", "list");
    fakeApi({
      [LIST]: () =>
        json([
          persona({ id: "pers_1", name: "Never asked" }),
          persona({
            id: "pers_2",
            name: "Queued",
            research_job: researchJob({ state: "queued", done: 0, started_at: null, finished_at: null }),
          }),
          persona({
            id: "pers_3",
            name: "Running",
            // An earlier run's findings are there, but the run under way is the news.
            researched_at: "2026-03-01T09:00:00Z",
            research_job: researchJob({ state: "running", done: 1, finished_at: null }),
          }),
          persona({ id: "pers_4", name: "Done", researched_at: "2026-03-08T14:00:40Z", research_job: researchJob() }),
          persona({
            id: "pers_5",
            name: "Failed",
            research_job: researchJob({ state: "failed", error: "The model could not be reached." }),
          }),
        ]),
    });
    await renderPersonas();
    const table = await screen.findByRole("list", { name: "Personas" });
    expect(researchOf(table), "one status per persona, in words").toEqual([
      "Researched 8 Mar 2026",
      "Research failed",
      "Not researched",
      "Researching…",
      "Researching…",
    ]);
  });

  it.each(["grid", "list"])("moves favorites to the top of the %s without leaving the collection", async (view) => {
    localStorage.setItem("personascore-personas-view", view);
    let favorited = false;
    const api = fakeApi({
      [LIST]: () =>
        json([persona({ id: "pers_1", name: "Architect" }), persona({ id: "pers_2", name: "CFO", favorited })]),
      "PATCH /api/projects/proj_1/personas/pers_2/favorite": () => {
        favorited = !favorited;
        return new Response(null, { status: 204 });
      },
    });
    const { user, address } = await renderPersonas();
    const roster = await screen.findByRole("list", { name: "Personas" });
    // The first link is the dashed item's, which adds to the collection; the personas follow it.
    const first = () => within(roster).getAllByRole("link")[1]?.textContent;
    expect(first()).toContain("Architect");

    const heart = within(roster).getByRole("button", { name: "Favorite Jim the CFO", pressed: false });
    await user.click(heart);
    await waitFor(() => expect(first()).toContain("CFO"));
    expect(heart.getAttribute("aria-pressed")).toBe("true");
    expect(address()).toBe("/p/proj_1/personas");

    await user.click(heart);
    await waitFor(() => expect(first()).toContain("Architect"));
    expect(heart.getAttribute("aria-pressed")).toBe("false");
    expect(api.sent("PATCH", `${PERSONAS}/pers_2/favorite`).map((call) => call.body)).toEqual([
      { favorited: true },
      { favorited: false },
    ]);
  });

  it("opens a persona's own page when its row is clicked", async () => {
    fakeApi({ [LIST]: () => json([persona({ id: "pers_1", name: "Head of Product" })]) });
    const { user, address } = await renderPersonas();
    await user.click(await screen.findByText("Head of Product"));
    expect(address(), "the row links to the persona's page").toBe("/p/proj_1/personas/pers_1");
  });

  it("keeps the current favorite state when saving fails", async () => {
    fakeApi({
      [LIST]: () => json([persona({ id: "pers_1", name: "CFO", favorited: true })]),
      "PATCH /api/projects/proj_1/personas/pers_1/favorite": () =>
        failure(503, "Favorites are temporarily unavailable."),
    });
    const { user } = await renderPersonas();
    await user.click(await screen.findByRole("button", { name: "Favorite Jim the CFO", pressed: true }));
    expect((await screen.findByRole("alert")).textContent).toContain("Favorites are temporarily unavailable.");
    expect(screen.getByRole("button", { name: "Favorite Jim the CFO", pressed: true })).toBeTruthy();
  });

  it("asks again every few seconds while a persona is being researched and the stream is not working", async () => {
    localStorage.setItem("personascore-personas-view", "list");
    // Time is faked but still passes, so the screen's own waits (and the test's) run as usual.
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let answers = 0;
    const api = fakeApi({
      [LIST]: () =>
        json([
          ++answers === 1
            ? persona({ research_job: researchJob({ state: "running", done: 1, finished_at: null }) })
            : persona({ researched_at: "2026-03-08T14:00:40Z", research_job: researchJob() }),
        ]),
    });
    await renderPersonas();
    const table = await screen.findByRole("list", { name: "Personas" });
    expect(researchOf(table), "under way at first").toEqual(["Researching…"]);
    await vi.advanceTimersByTimeAsync(3100);
    await waitFor(() =>
      expect(researchOf(table), "the finished research reached the list").toEqual(["Researched 8 Mar 2026"]),
    );
    await vi.advanceTimersByTimeAsync(10_000);
    expect(api.sent("GET", PERSONAS), "with nothing under way, the list is asked for only now and then").toHaveLength(
      2,
    );
  });

  it("says there are no personas yet when the project has none", async () => {
    fakeApi({ [LIST]: () => json([]) });
    await renderPersonas();
    expect(await screen.findByText("No personas or committees yet"), "the empty state is shown").toBeTruthy();
    expect(screen.queryByRole("list", { name: "Personas" }), "no empty table beside it").toBeNull();
    expect(
      screen.getByRole("link", { name: "Add persona or committee" }).getAttribute("href"),
      "adding one is still offered",
    ).toBe("/p/proj_1/personas/new");
  });

  it("shows why the list could not be loaded, and loads it on retry", async () => {
    let attempts = 0;
    fakeApi({ [LIST]: () => (++attempts === 1 ? failure(404, "That project was not found.") : json([])) });
    const { user } = await renderPersonas();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent, "the server's reason is shown").toContain("That project was not found.");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByText("No personas or committees yet"),
      "the retry asked again and showed the answer",
    ).toBeTruthy();
  });

  it("follows the project's event stream, so a persona added elsewhere reaches the list", async () => {
    const api = fakeApi({ [LIST]: () => json([]) });
    await renderPersonas();
    await waitFor(() =>
      expect(api.sent("GET", "/api/projects/proj_1/events"), "the stream of this project was opened").toHaveLength(1),
    );
  });

  it("asks before removing a persona, says past scores are kept, and only then sends the DELETE", async () => {
    localStorage.setItem("personascore-personas-view", "list");
    const list = [persona({ id: "pers_1", name: "Head of Product" }), persona({ id: "pers_2", name: "CFO" })];
    const api = fakeApi({
      [LIST]: () => json(list),
      "DELETE /api/projects/proj_1/personas/pers_2": () => {
        list.pop();
        return new Response(null, { status: 204 });
      },
    });
    const { user, address } = await renderPersonas();
    await user.click(await screen.findByRole("button", { name: "Remove Jim the CFO" }));
    const dialog = screen.getByRole("alertdialog", { name: "Remove Jim the CFO?" });
    expect(address(), "the button acts on the row without opening the persona's page").toBe("/p/proj_1/personas");
    expect(dialog.textContent, "the dialog says what is kept").toContain(
      "The scores they have already given are kept in past runs.",
    );
    expect(api.sent("DELETE", `${PERSONAS}/pers_2`), "nothing is removed before the answer").toHaveLength(0);

    await user.click(within(dialog).getByRole("button", { name: "Remove persona" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog"), "the dialog closed once removed").toBeNull());
    expect(api.sent("DELETE", `${PERSONAS}/pers_2`), "the persona asked about was removed, once").toHaveLength(1);
    expect(
      within(screen.getByRole("list", { name: "Personas" }))
        .getAllByRole("link")
        .map((link) => link.textContent),
      "its row is gone and the other persona stays",
    ).toEqual(["Add persona or committee", expect.stringContaining("Head of Product")]);
  });

  it("removes nothing when the confirmation is cancelled", async () => {
    localStorage.setItem("personascore-personas-view", "list");
    const api = fakeApi({ [LIST]: () => json([persona({ id: "pers_1", name: "CFO" })]) });
    const { user } = await renderPersonas();
    await user.click(await screen.findByRole("button", { name: "Remove Jim the CFO" }));
    await user.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog"), "the dialog closed").toBeNull());
    expect(api.sent("DELETE", `${PERSONAS}/pers_1`), "no DELETE was sent").toHaveLength(0);
    expect(screen.getByRole("button", { name: "Remove Jim the CFO" }), "the persona is still listed").toBeTruthy();
  });

  it("shows why a persona could not be removed, inside the dialog", async () => {
    localStorage.setItem("personascore-personas-view", "list");
    fakeApi({
      [LIST]: () => json([persona({ id: "pers_1", name: "CFO" })]),
      "DELETE /api/projects/proj_1/personas/pers_1": () => failure(404, "That persona was not found."),
    });
    const { user } = await renderPersonas();
    await user.click(await screen.findByRole("button", { name: "Remove Jim the CFO" }));
    const dialog = screen.getByRole("alertdialog");
    await user.click(within(dialog).getByRole("button", { name: "Remove persona" }));
    expect((await within(dialog).findByRole("alert")).textContent, "the server's reason is shown").toBe(
      "That persona was not found.",
    );
  });

  it("adds a persona or committee from the dashed item that leads the grid and the list", async () => {
    const api = fakeApi({ [LIST]: () => json([persona()]) });
    const { user, address } = await renderPersonas();
    /** The first item of the collection, ahead of the personas themselves. */
    const expectAddFirst = async (view: string) => {
      const roster = await screen.findByRole("list", { name: "Personas" });
      expect(roster.dataset.view).toBe(view);
      const add = within(roster).getAllByRole("listitem")[0];
      expect(
        within(add).getByRole("link", { name: "Add persona or committee" }).getAttribute("href"),
        `${view}: it opens the wizard`,
      ).toBe("/p/proj_1/personas/new");
    };
    await expectAddFirst("grid");
    expect(screen.getByRole("list", { name: "Personas" }).dataset.min, "the smaller cards").toBe("xs");
    await user.click(screen.getByRole("radio", { name: "List" }));
    await expectAddFirst("list");
    expect(screen.queryByRole("button", { name: "Add persona" }), "no button in the header").toBeNull();
    expect(screen.queryByRole("link", { name: "New committee" }), "nor a separate one for a committee").toBeNull();
    expect(screen.queryByRole("link", { name: "Browse directory" }), "no separate way into a directory").toBeNull();

    await user.click(screen.getByRole("link", { name: "Add persona or committee" }));
    expect(address(), "the wizard's first step").toBe("/p/proj_1/personas/new");
    expect(screen.queryByRole("textbox", { name: /Job title/ }), "no inline form opens").toBeNull();
    expect(api.sent("POST", PERSONAS), "nothing is created from the list itself").toHaveLength(0);
  });
});

describe("PersonasScreen views", () => {
  it("leads the grid card with the job title and keeps profile details in List", async () => {
    fakeApi({ [LIST]: () => json([persona({ description: "Owns the roadmap." })]) });
    const { user } = await renderPersonas();
    const roster = await screen.findByRole("list", { name: "Personas" });
    const card = entriesOf(roster)[0];
    expect(within(card).getByRole("heading", { name: "Head of Product" })).toBeTruthy();
    expect(within(card).getByText("Jim · Project persona")).toBeTruthy();
    expect(within(card).queryByText(/Default committee weight|Not researched|Owns the roadmap/)).toBeNull();
    expect(within(card).queryByRole("button", { name: /Remove/ })).toBeNull();

    await user.click(screen.getByRole("radio", { name: "List" }));
    const row = entriesOf(screen.getByRole("list", { name: "Personas" }))[0];
    expect(within(row).getByText(/Default committee weight/)).toBeTruthy();
    expect(within(row).getByRole("button", { name: /Remove/ })).toBeTruthy();
  });

  /** A shared listing with a portrait, so both sections have a face to show. */
  const directory = () =>
    json({
      reviewer: false,
      entries: [
        {
          id: "listing_1",
          snapshot_version: "v1",
          publisher: "Persona Score",
          origin: "editorial",
          character: {
            first_name: "Rosa",
            portrait: "data:image/webp;base64,Uk9TQQ==",
            face: "data:image/webp;base64,RkFDRQ==",
          },
          name: "Purchasing agent",
          segment: "US organizational procurement",
          buying_role: "gatekeeper",
          description: "",
          researched_at: "2026-12-08T00:00:00Z",
        },
      ],
    });

  it("opens in the portrait grid for both the project's personas and the shared ones", async () => {
    fakeApi({ [LIST]: () => json([persona()]), "GET /api/persona-directory": directory });
    await renderPersonas();
    const shared = await screen.findByRole("link", { name: /Rosa/ });
    const roster = screen.getByRole("list", { name: "Personas" });
    expect(screen.getByRole("radio", { name: "Grid" }).getAttribute("aria-checked"), "Grid is chosen").toBe("true");
    expect(roster.dataset.view).toBe("grid");
    const card = shared.closest("li")!;
    expect(within(card).getByRole("presentation").getAttribute("src"), "the listing's portrait heads its card").toBe(
      "data:image/webp;base64,Uk9TQQ==",
    );
    expect(within(card).queryByRole("button", { name: /^Add/ })).toBeNull();
  });

  it("shows the head crop in a row, where the whole figure would be too small to read", async () => {
    localStorage.setItem("personascore-personas-view", "list");
    fakeApi({ [LIST]: () => json([persona()]), "GET /api/persona-directory": directory });
    await renderPersonas();
    const row = (await screen.findByText(/Purchasing agent/)).closest("li")!;
    expect(within(row).getByRole("presentation").getAttribute("src")).toBe("data:image/webp;base64,RkFDRQ==");
  });

  it("keeps the rows a founder chose before the switch moved into the kit", async () => {
    // The key the screen has always used: a stored choice must survive the move to the kit's switch.
    localStorage.setItem("personascore-personas-view", "list");
    fakeApi({ [LIST]: () => json([persona()]), "GET /api/persona-directory": directory });
    await renderPersonas();
    expect((await screen.findByRole("list", { name: "Personas" })).dataset.view).toBe("list");
    expect(screen.getByRole("radio", { name: "List" }).getAttribute("aria-checked")).toBe("true");
  });

  it("holds a portrait not yet drawn with the role's initials", async () => {
    fakeApi({
      [LIST]: () =>
        json([
          persona({
            name: "Purchasing agent",
            character: null,
            character_job: researchJob({ state: "running", stage: "Drawing portrait…" }),
          }),
        ]),
    });
    await renderPersonas();
    const card = entriesOf(await screen.findByRole("list", { name: "Personas" }))[0];
    expect(within(card).getByText("PA"), "the initials stand in for the portrait").toBeTruthy();
    expect(within(card).queryByText("Drawing portrait…")).toBeNull();
  });

  it.each(["grid", "list"])("keeps failed artwork quiet in %s", async (view) => {
    localStorage.setItem("personascore-personas-view", view);
    fakeApi({
      [LIST]: () =>
        json([
          persona({
            name: "Security Reviewer",
            character: null,
            character_job: researchJob({ state: "failed", error: "The portrait is unavailable." }),
          }),
        ]),
    });
    await renderPersonas();
    const card = entriesOf(await screen.findByRole("list", { name: "Personas" }))[0];
    expect(within(card).getByText("SR")).toBeTruthy();
    expect(within(card).queryByText("The portrait is unavailable.")).toBeNull();
    expect(within(card).queryByRole("button", { name: /illustration|character/i })).toBeNull();
  });

  it("switches the collection to rows with List, and opens in the view last chosen", async () => {
    fakeApi({ [LIST]: () => json([persona()]), "GET /api/persona-directory": directory });
    const first = await renderPersonas();
    await screen.findByRole("link", { name: /Rosa/ });
    await first.user.click(screen.getByRole("radio", { name: "List" }));
    const roster = screen.getByRole("list", { name: "Personas" });
    expect(roster.dataset.view).toBe("list");
    expect(within(roster).getByRole("link", { name: "Purchasing agent" })).toBeTruthy();
    const row = within(roster).getByRole("link", { name: "Head of Product" }).closest("li")!;
    expect(within(row).getByRole("link", { name: "Head of Product" }), "a row still opens the persona").toBeTruthy();
    const remove = within(row).getByRole("button", { name: "Remove Jim the Head of Product" });
    expect(remove.textContent, "drawn as a bin, not as the word").toBe("");
    first.unmount();

    await renderPersonas();
    expect((await screen.findByRole("list", { name: "Personas" })).dataset.view, "the choice is remembered").toBe(
      "list",
    );
  });
});

it("requests artwork once when an older persona first appears without a character or generation job", async () => {
  const legacy = persona({ character: null, character_job: null });
  const api = fakeApi({
    [LIST]: () => json([legacy]),
    [`POST ${PERSONAS}/${legacy.id}/character`]: () => {
      legacy.character_job = researchJob({ state: "queued", stage: "Creating character…" });
      return json(legacy.character_job, 201);
    },
  });
  await renderPersonas();
  await waitFor(() => expect(api.sent("POST", `${PERSONAS}/${legacy.id}/character`)).toHaveLength(1));
  expect(screen.queryByText("Creating character…")).toBeNull();
});
