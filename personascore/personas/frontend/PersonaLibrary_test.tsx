// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The unified Personas view (docs/design/unified-personas.md) through the Personas route: the project's own
 * personas and the shared directory in one screen, one set of filters over both, and an old directory project link.
 * The search rule itself is tested directly. The API is a fake (api_testing.ts).
 */
import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { failure, fakeApi as fakeServer, json } from "@/general/frontend/backend_api/api_testing";
import type { DirectoryEntry } from "@/general/frontend/backend_api/types";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { matchesPersona, NO_FILTERS } from "./PersonaLibrary";
import { persona } from "./personas_testing";
import { personasScreens } from "./screens";

const LIST = "GET /api/projects/proj_1/personas";
const DIRECTORY = "GET /api/persona-directory";
const COMMITTEES = "GET /api/projects/proj_1/committees";

/** Default to an empty committee roster unless the case supplies one. */
const fakeApi = (answers: Parameters<typeof fakeServer>[0]) => fakeServer({ [COMMITTEES]: () => json([]), ...answers });

it("shows the three entry types in one alphabetical collection in either view", async () => {
  fakeApi({
    [LIST]: () => json([persona({ name: "Head of Product" })]),
    [DIRECTORY]: () => json({ reviewer: false, entries: [listing()] }),
    [COMMITTEES]: () => json([{ id: "com_1", name: "Acquisition committee", members: [] }]),
  });
  const { user } = await renderScreens(personasScreens, "/p/proj_1/personas");
  await screen.findByRole("link", { name: /^Acquisition committee/ });
  await screen.findByRole("link", { name: /^Purchasing agent/ });
  const expectOneCollection = () => {
    const items = within(screen.getByRole("list", { name: "Personas" }));
    expect(items.getAllByRole("link")).toEqual([
      items.getByRole("link", { name: "Add persona or committee" }),
      items.getByRole("link", { name: /^Acquisition committee/ }),
      items.getByRole("link", { name: /^Head of Product/ }),
      items.getByRole("link", { name: /^Purchasing agent/ }),
    ]);
  };
  expectOneCollection();
  await user.click(screen.getByRole("radio", { name: "List" }));
  expectOneCollection();
});

/** A shared listing, editorial and unresearched unless overridden. */
function listing(overrides: Partial<DirectoryEntry> = {}): DirectoryEntry {
  return {
    id: "listing_one",
    snapshot_version: "v1",
    publisher: "Persona Score",
    origin: "editorial",
    character: null,
    name: "Purchasing agent",
    segment: "Procurement",
    buying_role: "evaluator",
    description: "",
    researched_at: null,
    ...overrides,
  };
}

/** All entry links inside the collection, in order. */
const collection = () => screen.findByRole("list", { name: "Personas" });

/** The collection's personas and committees: every item after the dashed one that adds to it. */
const entries = async () =>
  within(await collection())
    .getAllByRole("listitem")
    .slice(1);

/** The link of the one entry left by a filter. */
async function onlyEntry() {
  const left = await entries();
  expect(left, "one entry matches").toHaveLength(1);
  return within(left[0]).getByRole("link");
}

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.removeItem("personascore-personas-view");
});

describe("the unified Personas view", () => {
  it("keeps an editable copy and its shared original independently browsable", async () => {
    fakeApi({
      [LIST]: () =>
        json([
          persona({ id: "pers_1" }),
          persona({ id: "pers_2", name: "Buyer", copied_from_listing_id: "listing_one" }),
        ]),
      [DIRECTORY]: () =>
        json({ reviewer: false, entries: [listing(), listing({ id: "listing_two", name: "Analyst", segment: "IT" })] }),
    });
    await renderScreens(personasScreens, "/p/proj_1/personas");
    const copied = (await screen.findByRole("link", { name: /^Purchasing agent/ })).closest("li")!;
    expect(within(copied).getByText("Shared persona")).toBeTruthy();
    expect(within(copied).queryByRole("button", { name: /^Add/ })).toBeNull();
    const other = screen.getByRole("link", { name: /^Analyst/ });
    expect(within(other.closest("li")!).queryByRole("button", { name: /^Add/ })).toBeNull();
    expect(other.getAttribute("href"), "a row opens the listing for this project").toBe(
      "/directory/listing_two?project=proj_1",
    );
    expect(await entries(), "after the item that adds to the collection").toHaveLength(4);
    const buyer = screen.getByRole("link", { name: /^Buyer\b/ }).closest("li")!;
    expect(within(buyer).getByText("Jim · Project persona")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Browse directory" }), "no separate directory link").toBeNull();
    expect(screen.queryByRole("link", { name: "Review listings" }), "only reviewers see the review link").toBeNull();
  });

  it("narrows all three entry types with one search and can isolate any type", async () => {
    fakeApi({
      [LIST]: () => json([persona({ id: "pers_1", name: "Head of Product", segment: "SaaS" })]),
      [DIRECTORY]: () =>
        json({ reviewer: true, entries: [listing(), listing({ id: "listing_two", name: "Product analyst" })] }),
      [COMMITTEES]: () =>
        json([{ id: "com_1", name: "Buying panel", description: "New product approval", members: [] }]),
    });
    const { user } = await renderScreens(personasScreens, "/p/proj_1/personas");
    expect(await screen.findByRole("link", { name: "Review listings" })).toBeTruthy();
    const search = screen.getByRole("searchbox", { name: "Search personas and committees" });
    await user.type(search, "product");
    expect(await entries()).toHaveLength(3);

    await user.click(screen.getByRole("radio", { name: "Committees" }));
    expect(await onlyEntry()).toBe(screen.getByRole("link", { name: /^Buying panel/ }));
    await user.click(screen.getByRole("radio", { name: "Shared" }));
    expect(await onlyEntry()).toBe(screen.getByRole("link", { name: /^Product analyst/ }));
    await user.click(screen.getByRole("radio", { name: "Project personas" }));
    expect((await onlyEntry()).textContent).toContain("Head of Product");

    await user.clear(search);
    await user.type(search, "no such entry");
    expect(screen.getByText("No matches")).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Personas" })).toBeNull();
  });

  it("keeps the roster usable when the shared personas cannot be loaded", async () => {
    fakeApi({
      [LIST]: () => json([persona()]),
      [DIRECTORY]: () => failure(503, "Directory unavailable"),
    });
    await renderScreens(personasScreens, "/p/proj_1/personas");
    expect(await screen.findByText("Shared personas could not be loaded")).toBeTruthy();
    expect(await entries()).toHaveLength(1);
  });

  it("sends an old directory link that names a project to that project's Personas", async () => {
    fakeApi({ [LIST]: () => json([]), [DIRECTORY]: () => json({ reviewer: false, entries: [listing()] }) });
    await renderScreens(personasScreens, "/directory?project=proj_1");
    expect(await screen.findByRole("link", { name: /^Purchasing agent/ })).toBeTruthy();
  });
});

describe("matchesPersona", () => {
  const someone = {
    name: "Head of Product",
    segment: "SaaS",
    description: "Owns the roadmap",
    buying_role: "evaluator" as const,
    character: { first_name: "Jim", portrait: "" },
  };

  it("matches any part of the first name, title, segment or description, ignoring case and spaces around", () => {
    const missed = ["jim", " PRODUCT ", "saas", "roadmap"].filter(
      (search) => !matchesPersona({ ...NO_FILTERS, search }, someone),
    );
    expect(missed, "every search should match").toEqual([]);
    expect(matchesPersona({ ...NO_FILTERS, search: "finance" }, someone)).toBe(false);
  });

  it("keeps only the chosen buying role", () => {
    expect(matchesPersona({ ...NO_FILTERS, role: "evaluator" }, someone)).toBe(true);
    expect(matchesPersona({ ...NO_FILTERS, role: "budget_owner" }, someone)).toBe(false);
  });
});

it("includes a committee in a buying-role filter when any of its members has that role", async () => {
  const approver = persona({ id: "per_1", name: "Finance lead", buying_role: "budget_owner" });
  const member = { persona_id: approver.id, name: approver.name, authoring_weight: 3 };
  fakeApi({
    [LIST]: () => json([approver]),
    [DIRECTORY]: () => json({ reviewer: false, entries: [] }),
    [COMMITTEES]: () =>
      json([
        { id: "com_1", name: "Budget review", members: [member] },
        { id: "com_2", name: "Unstaffed committee", members: [] },
      ]),
  });
  const { user } = await renderScreens(personasScreens, "/p/proj_1/personas");
  await screen.findByRole("link", { name: /^Budget review/ });
  await user.click(screen.getByRole("radio", { name: "Committees" }));
  await user.click(screen.getByRole("button", { name: /Buying role/ }));
  await user.click(await screen.findByRole("option", { name: "Budget owner" }));
  expect(await onlyEntry()).toBe(screen.getByRole("link", { name: /^Budget review/ }));
});
