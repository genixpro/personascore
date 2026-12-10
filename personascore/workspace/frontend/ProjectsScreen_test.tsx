// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The projects screen through its route (`/w/:workspace`): what it lists, what it shows when there is nothing to list or
 * the list fails, and the "New project" form from opening it to landing on the created project. The API is a fake
 * that records what was sent (api_testing.ts).
 */
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { insightsScreens } from "@/insights/frontend/screens";
import { workspaceScreens } from "./screens";
import { project } from "./workspace_testing";

const LIST = "GET /api/workspaces/workspace_1/projects";
const CREATE = "POST /api/workspaces/workspace_1/projects";

/**
 * Open the projects screen of `workspace_1` with the overview route used by project links.
 */
const renderProjects = () => renderScreens([...workspaceScreens, ...insightsScreens], "/w/workspace_1");

describe("ProjectsScreen", () => {
  it("lists the workspace's projects with name, product URL and created date, in the API's order", async () => {
    fakeApi({
      [LIST]: () =>
        json([
          project({
            id: "proj_2",
            name: "Beacon",
            product: { url: null, description: "", category: "", alternatives: [] },
            created_at: "2026-04-01T09:00:00Z",
          }),
          project({ id: "proj_1", name: "Acme Analytics", created_at: "2026-03-05T10:00:00Z" }),
        ]),
    });
    await renderProjects();
    const table = await screen.findByRole("grid", { name: "Projects" });
    // The first row group is the header; the body's rows are the projects.
    const rows = within(table).getAllByRole("row").slice(1);
    expect(
      rows.map((r) =>
        within(r)
          .getAllByRole("gridcell")
          .map((c) => c.textContent),
      ),
      "newest first, as the API returned them; a project without a website says so",
    ).toEqual([
      ["Not set", "1 Apr 2026"],
      ["https://acme.example", "5 Mar 2026"],
    ]);
    expect(
      rows.map((r) => within(r).getByRole("rowheader").textContent),
      "each row is named by its project",
    ).toEqual(["Beacon", "Acme Analytics"]);
  });

  it("keeps workspace billing navigation out of the projects content", async () => {
    fakeApi({ [LIST]: () => json([]) });
    await renderProjects();
    await screen.findByText("No projects yet");
    expect(screen.queryByRole("link", { name: /billing/i }), "billing lives in workspace navigation").toBeNull();
  });

  it("opens a project's overview when its row is clicked", async () => {
    fakeApi({ [LIST]: () => json([project({ id: "proj_1" })]), "GET /api/projects/proj_1": () => json(project()) });
    const { user, address } = await renderProjects();
    await user.click(await screen.findByText("Acme Analytics"));
    expect(address(), "the row links to the project's overview").toBe("/p/proj_1");
  });

  it("says there are no projects yet when the workspace has none", async () => {
    fakeApi({ [LIST]: () => json([]) });
    await renderProjects();
    expect(await screen.findByText("No projects yet"), "the empty state is shown").toBeTruthy();
    expect(screen.queryByRole("grid"), "no empty table beside it").toBeNull();
    expect(screen.getByRole("button", { name: "New project" }), "creating one is still offered").toBeTruthy();
  });

  it("shows why the list could not be loaded, and loads it on retry", async () => {
    let attempts = 0;
    fakeApi({
      [LIST]: () => (++attempts === 1 ? failure(403, "You are not a member of this workspace.") : json([])),
    });
    const { user } = await renderProjects();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent, "the server's reason is shown").toContain("You are not a member of this workspace.");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("No projects yet"), "the retry asked again and showed the answer").toBeTruthy();
  });

  it("creates a project from the form: posts the trimmed fields and opens the new project", async () => {
    const created = project({
      id: "proj_9",
      name: "Beacon",
      product: {
        url: "https://beacon.example",
        description: "Uptime alerts for small teams.",
        category: "",
        alternatives: [],
      },
    });
    const api = fakeApi({
      [LIST]: () => json([]),
      [CREATE]: () => json(created, 201),
    });
    const { user, address } = await renderProjects();
    await user.click(await screen.findByRole("button", { name: "New project" }));
    await user.type(screen.getByRole("textbox", { name: "Project name" }), "  Beacon ");
    await user.type(screen.getByRole("textbox", { name: "Product URL" }), "https://beacon.example");
    await user.type(screen.getByRole("textbox", { name: "Product description" }), "Uptime alerts for small teams.");
    await user.click(screen.getByRole("button", { name: "Create project" }));

    expect(
      await screen.findByRole("heading", { name: "Beacon", level: 1 }),
      "the new project's overview opened, drawn from the create response",
    ).toBeTruthy();
    expect(address(), "the address is the new project's").toBe("/p/proj_9");
    expect(
      api.sent("POST", "/api/workspaces/workspace_1/projects").map((c) => c.body),
      "exactly one project was posted, with the name trimmed",
    ).toEqual([
      { name: "Beacon", product: { url: "https://beacon.example", description: "Uptime alerts for small teams." } },
    ]);
    expect(
      api.sent("GET", "/api/projects/proj_9"),
      "the overview used the created project instead of asking for it again",
    ).toHaveLength(0);
  });

  it("sends no website and an empty brief when only the name is filled in", async () => {
    const api = fakeApi({
      [LIST]: () => json([]),
      [CREATE]: () =>
        json(
          project({
            id: "proj_9",
            name: "Beacon",
            product: { url: null, description: "", category: "", alternatives: [] },
          }),
          201,
        ),
    });
    const { user, address } = await renderProjects();
    await user.click(await screen.findByRole("button", { name: "New project" }));
    await user.type(screen.getByRole("textbox", { name: "Project name" }), "Beacon");
    await user.click(screen.getByRole("button", { name: "Create project" }));
    await screen.findByRole("heading", { name: "Beacon", level: 1 });
    expect(address(), "the project was created and opened").toBe("/p/proj_9");
    expect(
      api.sent("POST", "/api/workspaces/workspace_1/projects").map((c) => c.body),
      "an empty address is sent as null, not as an empty string",
    ).toEqual([{ name: "Beacon", product: { url: null, description: "" } }]);
  });

  it("does not post a project without a name", async () => {
    const api = fakeApi({ [LIST]: () => json([]) });
    const { user, address } = await renderProjects();
    await user.click(await screen.findByRole("button", { name: "New project" }));
    await user.click(screen.getByRole("button", { name: "Create project" }));
    expect(api.sent("POST", "/api/workspaces/workspace_1/projects"), "nothing was sent for an empty name").toHaveLength(
      0,
    );
    expect(address(), "the form stays open on the projects screen").toBe("/w/workspace_1");
    expect(
      screen.getByRole<HTMLInputElement>("textbox", { name: "Project name" }).validity.valueMissing,
      "the name field is the one marked as missing",
    ).toBe(true);
  });

  it("shows the server's reason in the form when creating fails, and keeps what was typed", async () => {
    fakeApi({ [LIST]: () => json([]), [CREATE]: () => failure(422, "The product URL must start with https://.") });
    const { user, address } = await renderProjects();
    await user.click(await screen.findByRole("button", { name: "New project" }));
    await user.type(screen.getByRole("textbox", { name: "Project name" }), "Beacon");
    await user.click(screen.getByRole("button", { name: "Create project" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent, "the reason is shown beside the form's buttons").toBe(
      "The product URL must start with https://.",
    );
    expect(address(), "a failed create does not navigate").toBe("/w/workspace_1");
    expect(
      screen.getByRole<HTMLInputElement>("textbox", { name: "Project name" }).value,
      "the name is still there to correct and resubmit",
    ).toBe("Beacon");
  });

  it("closes the form on Cancel without creating anything", async () => {
    const api = fakeApi({ [LIST]: () => json([]) });
    const { user } = await renderProjects();
    await user.click(await screen.findByRole("button", { name: "New project" }));
    await user.type(screen.getByRole("textbox", { name: "Project name" }), "Beacon");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("textbox", { name: "Project name" }), "the form is gone").toBeNull();
    expect(screen.getByRole("button", { name: "New project" }), "the button that opens it is back").toBeTruthy();
    expect(api.sent("POST", "/api/workspaces/workspace_1/projects"), "nothing was created").toHaveLength(0);
  });
});
