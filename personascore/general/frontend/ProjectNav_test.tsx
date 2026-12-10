// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The open project's part of the sidebar: a switcher naming the project, which opens a menu of the organisation's
 * other projects and the way back to all of them, and beneath it the project's own pages, marking the one the reader
 * is on. It appears only while the address is inside a project. Also the one place that checks the workspace's
 * section addresses against the routes of the modules it may not import.
 */
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { keys } from "@/general/frontend/backend_api/client";
import { newQueryClient, renderWithProviders } from "@/general/frontend/ui/testing";
import { personasHref } from "@/personas/frontend/links";
import { scoringHref } from "@/scorecards/frontend/links";
import { projectSectionHref } from "@/workspace/frontend/links";
import { ProjectNav } from "./ProjectNav";

/** Render the nav at `path`, with project proj_1 ("Acme") in org_1 and the organisation's `projects` cached. */
function renderAt(
  path: string,
  projects = [
    { id: "proj_1", name: "Acme" },
    { id: "proj_2", name: "Globex" },
  ],
) {
  const queryClient = newQueryClient();
  queryClient.setQueryData(keys.project("proj_1"), { id: "proj_1", org_id: "org_1", name: "Acme" });
  queryClient.setQueryData(
    keys.projects("org_1"),
    projects.map((p) => ({ ...p, org_id: "org_1" })),
  );
  return renderWithProviders(<ProjectNav />, { path, queryClient });
}

/** The links drawn with the app at `path`, as [text, address, whether marked current]. */
function linksAt(path: string): [string | null, string | null, boolean][] {
  renderAt(path);
  return screen
    .queryAllByRole("link")
    .map((l) => [l.textContent, l.getAttribute("href"), l.getAttribute("aria-current") === "page"]);
}

describe("ProjectNav", () => {
  it("links to the open project's overview, personas and Scoring, with the overview current on the overview", () => {
    expect(linksAt("/p/proj_1"), "four links, each inside the project in the address").toEqual([
      ["Overview", "/p/proj_1", true],
      ["Personas", "/p/proj_1/personas", false],
      ["Scoring", "/p/proj_1/scorecards", false],
      ["Improve", "/p/proj_1/improve", false],
    ]);
  });

  it("marks only Personas as current on the personas screen, not the overview above it", () => {
    expect(
      linksAt("/p/proj_1/personas").map(([text, , current]) => [text, current]),
      "the overview's address is a prefix of every project page, and must not count",
    ).toEqual([
      ["Overview", false],
      ["Personas", true],
      ["Scoring", false],
      ["Improve", false],
    ]);
  });

  it("opens Scoring on the scorecards and marks it current on a scorecard's page", () => {
    expect(linksAt("/p/proj_1/scorecards/card_1").filter(([, , current]) => current)).toEqual([
      ["Scoring", "/p/proj_1/scorecards", true],
    ]);
  });

  it("keeps Scoring marked as current on one run's page", () => {
    expect(
      linksAt("/p/proj_1/scores/run_1").map(([text, , current]) => [text, current]),
      "a run is part of the scores",
    ).toEqual([
      ["Overview", false],
      ["Personas", false],
      ["Scoring", true],
      ["Improve", false],
    ]);
  });

  it("groups the project's pages under one label, so they read as the project's own", () => {
    renderAt("/p/proj_1");
    const group = screen.getByRole("group", { name: "Acme" });
    expect(
      within(group)
        .getAllByRole("link")
        .map((l) => l.textContent),
      "the four pages are inside the group the project names",
    ).toEqual(["Overview", "Personas", "Scoring", "Improve"]);
  });

  it("names the open project on a switcher whose menu opens the organisation's other projects", async () => {
    const { user } = renderAt("/p/proj_1/personas");
    await user.click(screen.getByRole("button", { name: "Acme, switch project" }));
    const others = screen.getByRole("group", { name: "Other projects" });
    expect(
      within(others)
        .getAllByRole("menuitem")
        .map((item) => [item.textContent, item.getAttribute("href")]),
      "every project but the open one, each to its overview",
    ).toEqual([["Globex", "/p/proj_2"]]);
    expect(
      screen.getByRole("menuitem", { name: "All projects" }).getAttribute("href"),
      "and the way back to the organisation's list",
    ).toBe("/o/org_1");
  });

  it("offers only the way back to all projects when the organisation has no other", async () => {
    const { user } = renderAt("/p/proj_1", [{ id: "proj_1", name: "Acme" }]);
    await user.click(screen.getByRole("button", { name: "Acme, switch project" }));
    expect(
      screen.getAllByRole("menuitem").map((item) => item.textContent),
      "no empty group of other projects",
    ).toEqual(["All projects"]);
  });

  it.each(["/", "/o/org_1", "/no/such/page"])("shows nothing at %s, outside any project", (path) => {
    expect(linksAt(path), "there is no project to link into").toEqual([]);
    expect(screen.queryByRole("button"), "and no project to switch from").toBeNull();
  });

  it("keeps an odd project id inside its path segment in every link", () => {
    expect(
      linksAt("/p/a%3Fb/personas").map(([, href]) => href),
      "the id from the address is encoded again in each link",
    ).toEqual(["/p/a%3Fb", "/p/a%3Fb/personas", "/p/a%3Fb/scorecards", "/p/a%3Fb/improve"]);
  });
});

describe("the workspace's section addresses", () => {
  it("are the addresses the personas and scorecards modules register their screens at", () => {
    // The workspace may not import those modules, so it builds these addresses itself (workspace/frontend/links.ts);
    // this is what fails if either side is renamed without the other.
    expect(projectSectionHref("proj_1", "personas"), "the overview's link to personas").toBe(personasHref("proj_1"));
    expect(projectSectionHref("proj_1", "scorecards"), "the overview's link to Scoring").toBe(scoringHref("proj_1"));
  });
});
