// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * Saved committees through their routes: listed with the project's personas, created with each member at a weight of
 * its own, edited, and removed behind a confirmation. The API is a fake that records what was sent (api_testing.ts).
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link } from "react-router";
import { describe, expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { keys } from "@/general/frontend/backend_api/client";
import type { CommitteeOut } from "@/general/frontend/backend_api/types";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { newQueryClient, renderWithProviders } from "@/general/frontend/ui/testing";
import { CommitteeScreen } from "./Committees";
import { afterCommitteeSaved } from "./links";
import { persona } from "./personas_testing";
import { personasScreens } from "./screens";

const PERSONAS = { "GET /api/projects/proj_1/personas": () => json([HEAD, CFO]) };
const COMMITTEES = "/api/projects/proj_1/committees";
const HEAD = persona({ id: "per_1", name: "Head of Product", default_committee_weight: 2, character: null });
const CFO = persona({ id: "per_2", name: "CFO", default_committee_weight: 1, character: null });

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

describe("the committees on the Personas screen", () => {
  it("lists each committee with its members' weights in the group, beside the way to add one", async () => {
    fakeApi({ ...PERSONAS, [`GET ${COMMITTEES}`]: () => json([committee()]) });
    const { user } = await renderScreens(personasScreens, "/p/proj_1/personas");
    await screen.findByRole("link", { name: /^Procurement/ });
    await user.click(screen.getByRole("radio", { name: "List" }));
    const list = screen.getByRole("list", { name: "Personas" });
    expect(within(list).getByRole("link", { name: "Procurement" }).getAttribute("href")).toBe(
      "/p/proj_1/personas/committees/com_1",
    );
    expect(within(list).getByText("Authoring weight 4")).toBeTruthy();
    // A new committee starts where a new persona does: the wizard's first step asks which (NewPersonaWizard.tsx).
    expect(within(list).getByRole("link", { name: "Add persona or committee" }).getAttribute("href")).toBe(
      "/p/proj_1/personas/new",
    );
    localStorage.removeItem("personascore-personas-view");
  });
});

describe("CommitteeScreen", () => {
  it("resets the new committee form when the project changes", async () => {
    fakeApi({ "GET /api/persona-directory": () => json({ entries: [] }) });
    const queryClient = newQueryClient();
    queryClient.setQueryData(keys.personas("proj_1"), [HEAD]);
    queryClient.setQueryData(keys.personas("proj_2"), [CFO]);
    const { user } = renderWithProviders(
      <>
        <CommitteeScreen />
        <Link to="/p/proj_2/personas/committees/new">Other project&apos;s committee</Link>
      </>,
      { path: "/p/proj_1/personas/committees/new", route: "/p/:project/personas/committees/:committee", queryClient },
    );
    await user.type(await screen.findByRole("textbox", { name: /Name/ }), "Buying panel");
    await user.click(screen.getByRole("checkbox", { name: "Head of Product" }));
    await user.click(screen.getByRole("link", { name: "Other project's committee" }));
    expect(screen.getByRole<HTMLInputElement>("textbox", { name: /Name/ }).value).toBe("");
    expect(within(screen.getByRole("list", { name: "Chosen members" })).getByText("No members yet.")).toBeTruthy();
  });

  it("can reload unavailable shared choices without losing the committee's edits", async () => {
    let offline = true;
    fakeApi({
      ...PERSONAS,
      "GET /api/persona-directory": () =>
        offline
          ? failure(503, "Directory temporarily unavailable.")
          : json({ entries: [{ id: "listing_buyer", name: "Purchasing agent", segment: "Procurement" }] }),
    });
    const { user } = await renderScreens(personasScreens, "/p/proj_1/personas/committees/new");
    const name = await screen.findByRole<HTMLInputElement>("textbox", { name: /Name/ });
    await user.type(name, "Buying panel");
    await user.click(screen.getByRole("checkbox", { name: "CFO" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Shared personas could not be loaded");
    offline = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("checkbox", { name: "Purchasing agent" })).toBeTruthy();
    expect(screen.getByRole<HTMLInputElement>("checkbox", { name: "CFO" }).checked).toBe(true);
    expect(name.value).toBe("Buying panel");
  });

  it("creates a committee seating each chosen persona at its own weight, which can then be changed", async () => {
    const user = userEvent.setup();
    const api = fakeApi({ ...PERSONAS, [`POST ${COMMITTEES}`]: () => json(committee({ id: "com_new" }), 201) });
    const { address } = await renderScreens(personasScreens, "/p/proj_1/personas/committees/new");
    await user.type(await screen.findByRole("textbox", { name: /Name/ }), "Procurement");
    await user.click(screen.getByRole("checkbox", { name: "CFO" }));
    await user.click(screen.getByRole("checkbox", { name: "Head of Product" }));
    // The CFO counts for more in this group than its own weight of 1.
    // Each chosen member's weight sits beside its name in the chosen list.
    const chosen = screen.getByRole("list", { name: "Chosen members" });
    await user.click(within(chosen).getByRole("button", { name: /Authoring weight of CFO$/ }));
    await user.click(await screen.findByRole("option", { name: /^4/ }));
    await user.click(screen.getByRole("button", { name: "Create committee" }));
    await waitFor(() => expect(api.sent("POST", COMMITTEES)).toHaveLength(1));
    expect(api.sent("POST", COMMITTEES)[0].body).toEqual({
      name: "Procurement",
      description: "",
      // In the order chosen, each at the weight shown: the CFO's changed, the Head of Product's own.
      members: [
        { persona_id: "per_2", authoring_weight: 4 },
        { persona_id: "per_1", authoring_weight: 2 },
      ],
    });
    await waitFor(() => expect(address()).toBe("/p/proj_1/personas"));
  });

  it("will not save a committee without a name or anyone on it", async () => {
    fakeApi({ ...PERSONAS });
    await renderScreens(personasScreens, "/p/proj_1/personas/committees/new");
    expect(await screen.findByText("Give the committee a name.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Create committee" }).hasAttribute("disabled")).toBe(true);
  });

  it("edits a committee's members, sending the whole new list", async () => {
    const user = userEvent.setup();
    const api = fakeApi({
      ...PERSONAS,
      [`GET ${COMMITTEES}/com_1`]: () => json(committee()),
      [`PATCH ${COMMITTEES}/com_1`]: () => json(committee()),
    });
    await renderScreens(personasScreens, "/p/proj_1/personas/committees/com_1");
    await user.click(await screen.findByRole("checkbox", { name: "Head of Product" }));
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.sent("PATCH", `${COMMITTEES}/com_1`)).toHaveLength(1));
    expect(api.sent("PATCH", `${COMMITTEES}/com_1`)[0].body).toMatchObject({
      // The member already seated keeps its place and weight; the one added follows it.
      members: [
        { persona_id: "per_2", authoring_weight: 4 },
        { persona_id: "per_1", authoring_weight: 2 },
      ],
    });
  });

  it("keeps a chosen member in view while the search hides its row, and removes it from the chosen list", async () => {
    const user = userEvent.setup();
    fakeApi({
      ...PERSONAS,
      "GET /api/persona-directory": () => json({ reviewer: false, entries: [] }),
      [`GET ${COMMITTEES}/com_1`]: () => json(committee()),
    });
    await renderScreens(personasScreens, "/p/proj_1/personas/committees/com_1");
    await user.type(await screen.findByRole("searchbox", { name: "Add members" }), "head of");
    expect(screen.queryByRole("checkbox", { name: "CFO" }), "the search hides the seated member's row").toBeNull();
    const chosen = screen.getByRole("list", { name: "Chosen members" });
    expect(within(chosen).getByText("CFO"), "but it is still listed as chosen").toBeTruthy();
    await user.click(within(chosen).getByRole("button", { name: "Remove CFO" }));
    expect(screen.getByRole("alert").textContent).toBe("Choose at least one persona.");
    expect(screen.getByRole("button", { name: "Save changes" }).hasAttribute("disabled")).toBe(true);
  });

  it("lists a withdrawn shared member among the chosen and will not save until it is removed", async () => {
    const user = userEvent.setup();
    const withdrawn = committee({
      members: [
        ...committee().members,
        {
          persona_ref: { kind: "shared", listing_id: "listing_gone" },
          available: false,
          buying_role: null,
          persona_id: null,
          name: "Old listing",
          persona_color: null,
          character: null,
          authoring_weight: 2,
        },
      ],
    });
    fakeApi({
      ...PERSONAS,
      "GET /api/persona-directory": () => json({ reviewer: false, entries: [] }),
      [`GET ${COMMITTEES}/com_1`]: () => json(withdrawn),
    });
    await renderScreens(personasScreens, "/p/proj_1/personas/committees/com_1");
    const chosen = await screen.findByRole("list", { name: "Chosen members" });
    expect(within(chosen).getByText("No longer shared"), "the chosen list says why it cannot stay").toBeTruthy();
    expect(screen.queryByRole("checkbox", { name: "Old listing" }), "it is not offered again").toBeNull();
    expect(screen.getByText("Remove or replace unavailable shared personas.")).toBeTruthy();
    await user.click(within(chosen).getByRole("button", { name: "Remove Old listing" }));
    expect(screen.queryByText("Remove or replace unavailable shared personas.")).toBeNull();
    expect(screen.getByRole("button", { name: "Save changes" }).hasAttribute("disabled")).toBe(false);
  });

  it("removes a committee only after saying what happens to scorecards it judges", async () => {
    const user = userEvent.setup();
    const api = fakeApi({
      ...PERSONAS,
      [`GET ${COMMITTEES}/com_1`]: () => json(committee()),
      [`DELETE ${COMMITTEES}/com_1`]: () => new Response(null, { status: 204 }),
    });
    const { address } = await renderScreens(personasScreens, "/p/proj_1/personas/committees/com_1");
    await user.click(await screen.findByRole("button", { name: "Remove committee" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(within(dialog).getByText(/can still score pages/)).toBeTruthy();
    expect(api.sent("DELETE", `${COMMITTEES}/com_1`)).toEqual([]);
    await user.click(within(dialog).getByRole("button", { name: "Remove committee" }));
    await waitFor(() => expect(address()).toBe("/p/proj_1/personas"));
    expect(api.sent("DELETE", `${COMMITTEES}/com_1`)).toHaveLength(1);
  });
});

describe("afterCommitteeSaved", () => {
  it("goes back to the flow that asked, with the committee chosen, only within the project's own pages", () => {
    expect(afterCommitteeSaved("proj_1", "com_1", "/p/proj_1/scorecards/new/judges")).toBe(
      "/p/proj_1/scorecards/new/judges?committee=com_1",
    );
    expect(afterCommitteeSaved("proj_1", "com_1", "/p/proj_1/x?a=1")).toBe("/p/proj_1/x?a=1&committee=com_1");
    expect(afterCommitteeSaved("proj_1", "com_1", "https://evil.example/p/proj_1/")).toBe("/p/proj_1/personas");
    expect(afterCommitteeSaved("proj_1", "com_1", "/p/proj_2/scorecards")).toBe("/p/proj_1/personas");
    expect(afterCommitteeSaved("proj_1", "com_1", null)).toBe("/p/proj_1/personas");
  });
});

it("saves a shared member by reference without importing it", async () => {
  const api = fakeApi({
    ...PERSONAS,
    "GET /api/persona-directory": () =>
      json({
        reviewer: false,
        entries: [{ id: "listing_buyer", name: "Purchasing agent", segment: "Procurement", character: null }],
      }),
    [`POST ${COMMITTEES}`]: () => json(committee(), 201),
  });
  const { user } = await renderScreens(personasScreens, "/p/proj_1/personas/committees/new");
  await user.type(await screen.findByRole("textbox", { name: /Name/ }), "Buying panel");
  await user.click(await screen.findByRole("checkbox", { name: "Purchasing agent" }));
  await user.click(screen.getByRole("button", { name: "Create committee" }));
  expect(api.sent("POST", COMMITTEES)[0]?.body).toMatchObject({
    members: [{ persona_ref: { kind: "shared", listing_id: "listing_buyer" }, authoring_weight: 2 }],
  });
  expect(api.calls.some((call) => call.path.includes("/import/"))).toBe(false);
});
