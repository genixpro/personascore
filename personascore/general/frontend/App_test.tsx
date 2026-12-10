// @vitest-environment jsdom
// @module-tag integration
// @module-tag dom
/**
 * The whole web app, wired as main.tsx mounts it: the real providers, routes and screens run together, with only
 * the API faked (api_testing.ts). Run in local mode (`auth_dev_user`), so no sign-in page stands in the way.
 */
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { fakeApi, json, type ApiCall } from "@/general/frontend/backend_api/api_testing";
import type { ConfigOut } from "@/general/frontend/backend_api/types";
import { isLazyScreen } from "@/general/frontend/navigation/lazyScreen";
import { SCREENS } from "@/general/frontend/navigation/registry";
import { stubLayoutApis } from "@/general/frontend/ui/layout/shell_testing";
import "@/general/frontend/ui/testing";
import { me, project } from "@/workspace/frontend/workspace_testing";
import { App } from "./App";

beforeEach(() => stubLayoutApis());

/** The server's config in local mode: a fixed user, no sign-in. */
const CONFIG: ConfigOut = {
  firebase: { api_key: "test", auth_domain: "test.invalid", project_id: "test", app_id: "test" }, // pragma: allowlist secret
  auth_dev_user: "dev@example.com",
  events_origin: null,
};

/** A server with one user in one workspace that holds one project. */
function fakeServer(extra: Record<string, (call: ApiCall) => Response | Promise<Response>> = {}) {
  return fakeApi({
    "GET /api/config": () => json(CONFIG),
    "GET /api/me": () => json(me()),
    "GET /api/workspaces/workspace_1/projects": () => json([project()]),
    "GET /api/projects/proj_1": () => json(project()),
    // A new project: nobody to score the site yet, and nothing scored.
    "GET /api/projects/proj_1/personas": () => json([]),
    // Nobody has shared a persona yet: the Personas screen lists the shared ones under the project's own.
    "GET /api/persona-directory": () => json({ reviewer: false, entries: [] }),
    "GET /api/projects/proj_1/committees": () => json([]),
    "GET /api/projects/proj_1/score-runs": () => json([]),
    // The overview also reads these: no scorecard yet, nothing being improved.
    "GET /api/projects/proj_1/scorecards": () => json([]),
    "GET /api/projects/proj_1/loops": () => json([]),
    "GET /api/projects/proj_1/optimizations": () => json([]),
    ...extra,
  });
}

/** Opens the app at `path`, as a person following a link would. */
async function openApp(path: string) {
  // Screens load lazily (navigation/lazyScreen.tsx). Their code is loaded first: a click that navigates to a screen
  // not yet loaded suspends inside Testing Library's synchronous `act`, and React then never resumes it. That is
  // an artefact of the test environment; in a browser the navigation simply waits for the chunk.
  await Promise.all(
    SCREENS.map((s) => s.component)
      .filter(isLazyScreen)
      .map((s) => s.preload()),
  );
  // The app uses the browser's own address (BrowserRouter), so the test sets it before mounting.
  window.history.pushState({}, "", path);
  const user = userEvent.setup();
  render(<App />);
  return { user, address: () => window.location.pathname };
}

describe("the app", () => {
  it("lists shared personas on the project's Personas screen, with no separate directory in the sidebar", async () => {
    fakeServer();
    await openApp("/p/proj_1/personas");
    await screen.findByRole("radio", { name: "Shared" });
    const side = within(screen.getByRole("complementary"));
    expect(side.getByRole("link", { name: "Personas" }), "Personas stays the one way in").toBeTruthy();
    expect(side.queryByRole("link", { name: "Persona directory" }), "no second persona destination").toBeNull();
  });

  it("opens on the user's projects in local mode, inside the frame, without asking anyone to sign in", async () => {
    fakeServer();
    const { address, user } = await openApp("/");
    const table = await screen.findByRole("grid", { name: "Projects" });
    expect(within(table).getByText("Acme Analytics"), "the workspace's project is listed").toBeTruthy();
    expect(address(), "the root redirected to the user's first workspace").toBe("/w/workspace_1");

    const side = within(screen.getByRole("complementary"));
    expect(
      side.getByRole("link", { name: "Persona Score, home" }),
      "the frame carries the product's name",
    ).toBeTruthy();
    expect(side.getByText("dev@example.com"), "the sidebar names the local user").toBeTruthy();
    await user.click(side.getByRole("button", { name: "Workspace", expanded: false }));
    expect(
      side.getByRole("link", { name: "Projects" }).getAttribute("aria-current"),
      "the sidebar's link to the open page is marked current",
    ).toBe("page");
    expect(document.title, "the browser tab names the page and the product").toBe("Projects · Persona Score");
  });

  it("opens a project from the list on its overview", async () => {
    fakeServer();
    const { user, address } = await openApp("/w/workspace_1");
    await user.click(await screen.findByText("Acme Analytics"));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Acme Analytics" }),
      "the project's overview opened",
    ).toBeTruthy();
    expect(address(), "at the project's address").toBe("/p/proj_1");
    expect(
      await screen.findByRole("region", { name: "Get your first score" }),
      "with a new project's steps to its first score",
    ).toBeTruthy();
  });

  it("shows the sidebar during a cold project address lookup", async () => {
    let resolveAddress!: (response: Response) => void;
    const address = new Promise<Response>((resolve) => {
      resolveAddress = resolve;
    });
    fakeServer({
      "GET /api/projects/acme/address?": () => address,
      "GET /api/projects/acme": () => json(project({ url_segment: "acme" })),
    });

    await openApp("/p/acme");
    await screen.findByText("Opening the page…");
    const side = within(screen.getByRole("complementary"));
    expect(side.getByRole("link", { name: "Personas" }), "project navigation is available while waiting").toBeTruthy();
    expect(within(screen.getByRole("main")).getByRole("status").textContent).toBe("Opening the page…");

    resolveAddress(json({ project: { segment: "acme", id: "proj_1" }, resources: {} }));
    await screen.findByRole("heading", { level: 1, name: "Acme Analytics" });
  });

  it("keeps the sidebar mounted and usable while navigating to an uncached address", async () => {
    fakeServer({
      "GET /api/workspaces/workspace_1/projects": () => json([project({ url_segment: "acme" })]),
      "GET /api/projects/acme/address?": () => new Promise<Response>(() => {}),
      "GET /api/projects/acme": () => json(project({ url_segment: "acme" })),
    });
    const { user } = await openApp("/w/workspace_1");
    const projectRow = await screen.findByText("Acme Analytics");
    const sidebar = screen.getByRole("complementary");
    const home = within(sidebar).getByRole("link", { name: "Persona Score, home" });

    await user.click(projectRow);
    await screen.findByText("Opening the page…");
    expect(screen.getByRole("complementary")).toBe(sidebar);

    await user.click(home);
    await screen.findByRole("grid", { name: "Projects" });
    expect(screen.getByRole("complementary")).toBe(sidebar);
  });

  it("shows the open project's links in the sidebar, and moves between its screens with them", async () => {
    fakeServer();
    const { user, address } = await openApp("/p/proj_1");
    await screen.findByRole("heading", { level: 1, name: "Acme Analytics" });
    const side = within(screen.getByRole("complementary"));
    expect(
      side.getByRole("button", { name: "Acme Analytics, switch project" }),
      "the project is named on its switcher, which leads back to the other projects",
    ).toBeTruthy();
    expect(
      side.getAllByRole("link").map((l) => l.textContent),
      "only the project's own pages are visible under its switcher",
    ).toEqual(["Persona Score", "Overview", "Personas", "Scoring", "Improve"]);

    await user.click(side.getByRole("link", { name: "Personas" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Personas" }),
      "the personas screen opened",
    ).toBeTruthy();
    expect(address(), "at the project's personas").toBe("/p/proj_1/personas");
    expect(
      side.getByRole("link", { name: "Personas" }).getAttribute("aria-current"),
      "and its link is the one marked current",
    ).toBe("page");

    await user.click(side.getByRole("link", { name: "Scoring" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Scoring" }), "Scoring opened").toBeTruthy();
    expect(address(), "at the project's scorecards").toBe("/p/proj_1/scorecards");
  });

  it("shows no project links in the sidebar outside a project", async () => {
    fakeServer();
    await openApp("/w/workspace_1");
    await screen.findByRole("grid", { name: "Projects" });
    const side = within(screen.getByRole("complementary"));
    expect(side.queryByRole("link", { name: "Overview" }), "a workspace's page is not inside a project").toBeNull();
    expect(side.queryByRole("link", { name: "Scoring" }), "so none of a project's links are drawn").toBeNull();
  });

  it("shows a not-found page inside the frame for an address no screen answers at", async () => {
    fakeServer();
    await openApp("/no/such/page");
    expect(await screen.findByText("There is nothing at this address"), "the address is reported").toBeTruthy();
    expect(
      screen.getByRole("link", { name: "Go to projects" }).getAttribute("href"),
      "with a way back to the projects",
    ).toBe("/");
    expect(screen.getByRole("complementary"), "the frame's navigation stays usable").toBeTruthy();
  });

  it("sends no sign-in header in local mode, where the server has a fixed user", async () => {
    const api = fakeServer();
    await openApp("/w/workspace_1");
    await screen.findByRole("grid", { name: "Projects" });
    expect(
      api.calls.map((c) => c.path),
      "the app asked for its config, the user and the projects",
    ).toEqual(expect.arrayContaining(["/api/config", "/api/me", "/api/workspaces/workspace_1/projects"]));
    expect(
      api.calls.filter((c) => c.authorization !== null),
      "no request carried an Authorization header",
    ).toEqual([]);
  });
});
