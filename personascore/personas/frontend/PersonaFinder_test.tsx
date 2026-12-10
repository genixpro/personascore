// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The persona finder shared by the committee form and the scorecard wizard: project personas, shared personas and
 * saved committees in one searchable, filterable list. The API is a fake (api_testing.ts).
 */
import { screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { keys } from "@/general/frontend/backend_api/client";
import type { CommitteeOut, DirectoryEntry } from "@/general/frontend/backend_api/types";
import { newQueryClient, renderWithProviders } from "@/general/frontend/ui/testing";
import { PersonaFinder, type PersonaChoice } from "./PersonaFinder";
import { persona } from "./personas_testing";

const PERSONAS = "GET /api/projects/proj_1/personas";
const DIRECTORY = "GET /api/persona-directory";
const COMMITTEES = "GET /api/projects/proj_1/committees";

const HEAD = persona({ id: "per_1", name: "Head of Product", buying_role: "budget_owner", character: null });
const ANALYST = persona({
  id: "per_2",
  name: "Computer systems analyst",
  segment: "US organizations evaluating IT changes",
  buying_role: "evaluator",
  copied_from_listing_id: "listing_analyst",
  favorited: true,
  character: null,
});

function listing(overrides: Partial<DirectoryEntry> = {}): DirectoryEntry {
  return {
    id: "listing_buyer",
    snapshot_version: "v1",
    publisher: "Harbor Labs",
    origin: "community",
    character: null,
    name: "Purchasing agent",
    segment: "US organizational procurement",
    buying_role: "evaluator",
    description: "Compares suppliers and writes the purchase order.",
    researched_at: "2026-11-02T09:00:00Z",
    ...overrides,
  };
}

function committee(overrides: Partial<CommitteeOut> = {}): CommitteeOut {
  return {
    id: "com_1",
    project_id: "proj_1",
    name: "Procurement",
    description: "Who signs off a purchase.",
    members: [
      {
        persona_ref: null,
        available: true,
        buying_role: "budget_owner",
        persona_id: "per_1",
        name: "Head of Product",
        persona_color: "teal",
        character: null,
        authoring_weight: 4,
      },
    ],
    created_at: "2026-03-07T09:00:00Z",
    ...overrides,
  };
}

const SHARED = [
  listing(),
  listing({ id: "listing_analyst", name: "Computer systems analyst", buying_role: "evaluator" }),
  listing({ id: "listing_nurse", name: "Registered nurse", segment: "US hospital systems", buying_role: "user" }),
];

function everything() {
  return fakeApi({
    [PERSONAS]: () => json([HEAD, ANALYST]),
    [DIRECTORY]: () => json({ reviewer: false, entries: SHARED }),
    [COMMITTEES]: () => json([committee(), committee({ id: "com_empty", name: "Nobody", members: [] })]),
  });
}

/** The finder over local state, with the choice printed, as a form uses it. */
function Pick({ single, committees }: { single?: boolean; committees?: boolean }) {
  const [choice, setChoice] = useState<PersonaChoice>({ personas: [], committee: null });
  return (
    <>
      <PersonaFinder
        projectId="proj_1"
        label="Members"
        chosenLabel="Chosen members"
        emptyChosen="No members yet."
        searchLabel="Add members"
        selection={single ? "single" : "multiple"}
        personas={choice.personas}
        committee={committees ? choice.committee : undefined}
        onChange={setChoice}
        empty={<p>Nothing to choose from.</p>}
      />
      <p data-testid="choice">{JSON.stringify(choice)}</p>
    </>
  );
}

const choice = () => JSON.parse(screen.getByTestId("choice").textContent ?? "") as PersonaChoice;
/** The matches' names, in the order shown. */
const names = () => [...document.querySelectorAll(".finder-rows .check-label")].map((label) => label.textContent);
const search = () => screen.getByRole("searchbox", { name: "Add members" });

describe("PersonaFinder", () => {
  it("offers the project's personas first, favorites leading, then shared ones, and reports what is chosen", async () => {
    everything();
    const { user } = renderWithProviders(<Pick />);
    await screen.findByRole("checkbox", { name: "Purchasing agent" });
    expect(names(), "the favorite, the project's other persona, then the shared ones by name").toEqual([
      "Computer systems analyst",
      "Head of Product",
      "Purchasing agent",
      "Registered nurse",
    ]);
    await user.click(screen.getByRole("checkbox", { name: "Purchasing agent" }));
    await user.click(screen.getByRole("checkbox", { name: "Head of Product" }));
    expect(choice(), "a shared persona is chosen by its listing, in the order chosen").toEqual({
      personas: ["listing_buyer", "per_1"],
      committee: null,
    });
  });

  it("offers a shared persona the project has copied once, as the project's copy", async () => {
    everything();
    renderWithProviders(<Pick />);
    await screen.findByRole("checkbox", { name: "Purchasing agent" });
    const analysts = screen.getAllByRole("checkbox", { name: "Computer systems analyst" });
    expect(analysts, "the listing it was copied from is not offered beside it").toHaveLength(1);
    expect(analysts[0].getAttribute("aria-describedby"), "and the one offered is the project's").toBeTruthy();
    expect(screen.getByText("Project persona · US organizations evaluating IT changes")).toBeTruthy();
  });

  it("finds a persona by where they work, and keeps a chosen one listed while the search hides it", async () => {
    everything();
    const { user } = renderWithProviders(<Pick />);
    await user.click(await screen.findByRole("checkbox", { name: "Head of Product" }));
    await user.type(search(), "hospital");
    expect(names(), "the segment is searched, not only the name").toEqual(["Registered nurse"]);
    const chosen = screen.getByRole("list", { name: "Chosen members" });
    expect(within(chosen).getByText("Head of Product"), "the choice stays in view").toBeTruthy();
  });

  it("narrows by where a persona is from and by buying role, counting what the search matches", async () => {
    everything();
    const { user } = renderWithProviders(<Pick />);
    await screen.findByRole("checkbox", { name: "Purchasing agent" });
    expect(screen.getByRole("radio", { name: "All 4" })).toBeTruthy();
    expect(
      screen.queryByRole("radio", { name: /Committees/ }),
      "committees are offered only when asked for",
    ).toBeNull();
    await user.click(screen.getByRole("radio", { name: "Shared 2" }));
    expect(names()).toEqual(["Purchasing agent", "Registered nurse"]);
    await user.click(screen.getByRole("button", { name: /Buying role/ }));
    await user.click(await screen.findByRole("option", { name: "User" }));
    expect(names(), "both filters apply").toEqual(["Registered nurse"]);
    expect(screen.getByRole("radio", { name: "Project personas 0" }), "the counts follow the role").toBeTruthy();
  });

  it("opens a row to its description, publisher and research date", async () => {
    everything();
    const { user } = renderWithProviders(<Pick />);
    await user.click(await screen.findByRole("button", { name: "Details of Purchasing agent" }));
    expect(screen.getByText("Compares suppliers and writes the purchase order.")).toBeTruthy();
    expect(screen.getByText(/Community · Harbor Labs · Researched 2026-11-02/)).toBeTruthy();
    const profile = screen.getByRole("link", { name: "Open full profile in a new tab" });
    expect(profile.getAttribute("href")).toBe("/directory/listing_buyer?project=proj_1");
    expect(profile.textContent, "the glyph says it opens elsewhere, so the words need not").toBe("Full profile");
    expect(profile.querySelector("svg")).not.toBeNull();
  });

  it("chooses one persona or one saved committee when committees are offered", async () => {
    everything();
    const { user } = renderWithProviders(<Pick single committees />);
    await user.click(await screen.findByRole("radio", { name: "Procurement" }));
    expect(choice(), "a committee is reported apart from personas").toEqual({ personas: [], committee: "com_1" });
    expect(screen.queryByRole("radio", { name: "Nobody" }), "a committee with no one on it is not offered").toBeNull();
    await user.click(screen.getByRole("radio", { name: "Head of Product" }));
    expect(choice(), "choosing a persona replaces the committee").toEqual({ personas: ["per_1"], committee: null });
    await user.click(screen.getByRole("radio", { name: "Committees 1" }));
    expect(names(), "the Show filter narrows to committees").toContain("Procurement");
    expect(screen.queryByRole("radio", { name: "Head of Product" })).toBeNull();
  });

  it("offers no committee as a member, even when another screen has already loaded them", async () => {
    everything();
    const queryClient = newQueryClient();
    // The scorecard wizard reads the committees under the same key, so they can be cached before this form opens.
    queryClient.setQueryData(keys.committees("proj_1"), [committee()]);
    renderWithProviders(<Pick />, { queryClient });
    await screen.findByRole("checkbox", { name: "Purchasing agent" });
    expect(screen.queryByRole("checkbox", { name: "Procurement" }), "a committee cannot sit on a committee").toBeNull();
    expect(screen.getByRole("radio", { name: "All 4" }), "and it is not counted").toBeTruthy();
  });

  it("keeps the project's personas choosable while the shared ones cannot be read, and retries", async () => {
    let offline = true;
    fakeApi({
      [PERSONAS]: () => json([HEAD]),
      [DIRECTORY]: () =>
        offline ? failure(503, "Directory temporarily unavailable.") : json({ reviewer: false, entries: SHARED }),
    });
    const { user } = renderWithProviders(<Pick />);
    await user.click(await screen.findByRole("checkbox", { name: "Head of Product" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Shared personas could not be loaded");
    offline = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("checkbox", { name: "Purchasing agent" })).toBeTruthy();
    expect(choice().personas, "the choice survives the retry").toEqual(["per_1"]);
  });

  it("says so in the caller's words when there is nothing to choose from", async () => {
    fakeApi({ [PERSONAS]: () => json([]), [DIRECTORY]: () => json({ reviewer: false, entries: [] }) });
    renderWithProviders(<Pick />);
    expect(await screen.findByText("Nothing to choose from.")).toBeTruthy();
    expect(screen.queryByRole("searchbox"), "there is nothing to search").toBeNull();
  });
});
