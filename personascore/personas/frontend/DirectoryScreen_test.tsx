// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The directory's addresses through their routes: `/directory` sending an old link on (one naming a project is
 * covered in PersonaLibrary_test.tsx), and a listing shown as the persona profile whose Make an editable copy opens the
 * creation wizard on it. The API is a fake (api_testing.ts).
 */
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { draftKey } from "./NewPersonaWizard";
import { research } from "./personas_testing";
import { personasScreens } from "./screens";

afterEach(() => sessionStorage.clear());

/** An editorial listing with the sample research. */
function researchedListing() {
  return {
    id: "listing_one",
    snapshot_version: "revision",
    character: null,
    name: "Purchasing agent",
    description: "Compares suppliers.",
    buying_role: "gatekeeper",
    origin: "editorial",
    publisher: "Persona Score",
    segment: "Procurement",
    researched_at: "2026-12-08T00:00:00Z",
    research: research(),
  };
}

/** A server holding the listing and two projects the visitor may copy it to. */
function fakeServer(
  projects = () =>
    json([
      { id: "proj_1", name: "Receiver" },
      { id: "proj_2", name: "Research" },
    ]),
) {
  return fakeApi({
    "GET /api/persona-directory/listing_one": () => json(researchedListing()),
    "GET /api/me": () => json({ workspaces: [{ id: "workspace_one", name: "Team" }] }),
    "GET /api/workspaces/workspace_one/projects": projects,
  });
}

describe("the /directory address", () => {
  it("sends a link that names no project to the root, which opens the workspace's projects", async () => {
    fakeApi({});
    const { address } = await renderScreens(personasScreens, "/directory");
    await waitFor(() => expect(address(), "no list of its own is drawn").toBe("/"));
  });
});

describe("DirectoryDetailScreen", () => {
  it("shows the published research modules with a way to make a copy to edit", async () => {
    fakeServer();
    const { user } = await renderScreens(personasScreens, "/directory/listing_one?project=proj_1");
    await user.click(await screen.findByRole("tab", { name: "Research settings" }));
    expect(screen.getAllByText("Included", { selector: "dd" })).toHaveLength(4);
    expect(screen.getAllByText("Not included", { selector: "dd" })).toHaveLength(4);
    expect(screen.getByRole("button", { name: "Make an editable copy" })).toBeTruthy();
  });

  it("shows a listing as the persona profile, named once, with Make an editable copy and its publisher", async () => {
    fakeServer();
    await renderScreens(personasScreens, "/directory/listing_one");
    await screen.findByRole("tab", { name: "Overview" });
    expect(screen.getAllByText("Purchasing agent"), "the name appears once, as the heading").toHaveLength(1);
    expect(screen.getAllByText("Compares suppliers."), "the description appears once").toHaveLength(1);
    expect(
      await screen.findByRole("button", { name: "Make an editable copy" }),
      "the import stays available",
    ).toBeTruthy();
    expect(screen.getByText("Published by").nextSibling?.textContent, "the publisher is among the facts").toBe(
      "Persona Score",
    );
    expect(screen.queryByRole("link", { name: "Browse directory" }), "there is no directory list to go to").toBeNull();
  });

  it("opens the wizard at Review on this listing for the chosen project, copying nothing itself", async () => {
    const { calls } = fakeServer();
    const unfinished = { start: "scratch", name: "Director of Product" };
    sessionStorage.setItem(draftKey("proj_2"), JSON.stringify(unfinished));
    const { user, address } = await renderScreens(personasScreens, "/directory/listing_one?project=proj_1");
    await user.click(await screen.findByRole("button", { name: "Make an editable copy" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Make an editable copy" }));
    const destination = await dialog.findByRole("button", { name: /Destination project/ });
    expect(destination.textContent, "the originating project is suggested").toContain("Team / Receiver");
    await user.click(destination);
    await user.click(await screen.findByRole("option", { name: "Team / Research" }));
    await user.click(dialog.getByRole("button", { name: "Continue to review" }));
    expect(await screen.findByRole("button", { name: "Add this persona" })).toBeTruthy();
    expect(JSON.parse(sessionStorage.getItem(draftKey("proj_2")) ?? "{}")).toEqual(unfinished);
    await waitFor(() =>
      expect(address(), "the chosen project's Review step").toBe("/p/proj_2/personas/new/review?copy"),
    );
    expect(JSON.parse(sessionStorage.getItem(draftKey("proj_2", true)) ?? "{}"), "a draft in copy mode").toMatchObject({
      start: "directory",
      listing: { key: "listing_one", snapshot_version: "revision", name: "Purchasing agent", segment: "Procurement" },
    });
    expect(
      calls.filter((c) => c.method === "POST"),
      "the copy is made from the wizard, not from here",
    ).toHaveLength(0);
  });

  it("asks for the destination only after opening the dialog and returns focus on cancel", async () => {
    const { calls } = fakeServer();
    const { user, address } = await renderScreens(personasScreens, "/directory/listing_one");
    const trigger = await screen.findByRole("button", { name: "Make an editable copy" });
    expect(screen.queryByText("Destination project"), "the destination is absent from the profile").toBeNull();
    expect(
      calls.some((call) => call.path.endsWith("/projects")),
      "projects are loaded on demand",
    ).toBe(false);
    await user.click(trigger);
    const dialog = within(await screen.findByRole("dialog", { name: "Make an editable copy" }));
    await dialog.findByRole("button", { name: /Destination project/ });
    expect(dialog.getByRole("button", { name: "Continue to review" }).hasAttribute("disabled")).toBe(true);
    await user.keyboard("{Escape}");
    await waitFor(() => expect(document.activeElement, "focus returns to the profile action").toBe(trigger));
    expect(address(), "cancel leaves the visitor on the profile").toBe("/directory/listing_one");
  });

  it("offers a retry within the dialog when projects fail to load", async () => {
    let fail = true;
    fakeServer(() => (fail ? failure(500, "Projects unavailable") : json([{ id: "proj_1", name: "Receiver" }])));
    const { user } = await renderScreens(personasScreens, "/directory/listing_one?project=proj_1");
    await user.click(await screen.findByRole("button", { name: "Make an editable copy" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Make an editable copy" }));
    expect((await dialog.findByRole("alert")).textContent, "the failure appears in the dialog").toContain(
      "Projects could not be loaded",
    );
    fail = false;
    await user.click(dialog.getByRole("button", { name: "Try again" }));
    expect((await dialog.findByRole("button", { name: /Destination project/ })).textContent).toContain(
      "Team / Receiver",
    );
  });

  it("offers a path to create a project when there are no destinations", async () => {
    fakeServer(() => json([]));
    const { user } = await renderScreens(personasScreens, "/directory/listing_one");
    await user.click(await screen.findByRole("button", { name: "Make an editable copy" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Make an editable copy" }));
    expect((await dialog.findByRole("link", { name: "Open workspaces" })).getAttribute("href")).toBe("/");
    expect(dialog.getByRole("button", { name: "Continue to review" }).hasAttribute("disabled")).toBe(true);
  });

  it("leads back to the Personas screen the visitor came from", async () => {
    fakeServer();
    await renderScreens(personasScreens, "/directory/listing_one?project=proj_1");
    expect(
      within(await screen.findByRole("navigation", { name: "Breadcrumb" }))
        .getByRole("link", { name: "Personas" })
        .getAttribute("href"),
      "the project named in the address",
    ).toBe("/p/proj_1/personas");
  });
});
