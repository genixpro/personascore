// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The workspace's sidebar links: one per organisation, each to that organisation's projects, labelled so they can
 * be told apart. Rendered with the user's organisations already in the query cache, or against a fake API (api_testing.ts).
 */
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { failure, fakeApi } from "@/general/frontend/backend_api/api_testing";
import { keys } from "@/general/frontend/backend_api/client";
import type { OrgOut } from "@/general/frontend/backend_api/types";
import { newQueryClient, renderWithProviders } from "@/general/frontend/ui/testing";
import { WorkspaceNav } from "./WorkspaceNav";
import { me, org } from "./workspace_testing";

/** Render the links for a user in `orgs`, with the app at `path`. */
function renderNav(orgs: OrgOut[], path = "/") {
  const queryClient = newQueryClient();
  queryClient.setQueryData(keys.me, me(orgs));
  return renderWithProviders(<WorkspaceNav />, { path, queryClient });
}

describe("WorkspaceNav", () => {
  it("labels a single organisation's link by what it opens, and marks it current on that page", async () => {
    const { user } = renderNav([org({ id: "org_1" })], "/o/org_1");
    await user.click(screen.getByRole("button", { name: "Workspace", expanded: false }));
    const link = screen.getByRole("link", { name: "Projects" });
    expect(link.getAttribute("href"), "the link opens the organisation's projects").toBe("/o/org_1");
    expect(link.getAttribute("aria-current"), "the open page's link is marked current").toBe("page");
  });

  it("labels each link with its organisation's name when the user belongs to several", async () => {
    const { user } = renderNav([
      org({ id: "org_1", name: "Ada's workspace" }),
      org({ id: "org_2", name: "Acme", personal: false }),
    ]);
    await user.click(screen.getByRole("button", { name: "Workspace" }));
    const links = screen.getAllByRole("link");
    expect(
      links.map((l) => [l.textContent, l.getAttribute("href")]),
      "each workspace has its own projects and billing destinations",
    ).toEqual([
      ["Ada's workspace", "/o/org_1"],
      ["Ada's workspace team", "/o/org_1/settings/members"],
      ["Ada's workspace Judges", "/o/org_1/judges"],
      ["Ada's workspace billing & usage", "/o/org_1/billing"],
      ["Acme", "/o/org_2"],
      ["Acme team", "/o/org_2/settings/members"],
      ["Acme Judges", "/o/org_2/judges"],
      ["Acme billing & usage", "/o/org_2/billing"],
    ]);
  });

  it("leaves the organisation's link out inside a project, where the project switcher leads back to it", () => {
    renderNav([org({ id: "org_1" })], "/p/proj_1/personas");
    expect(screen.queryByRole("link", { name: "Projects" }), "the switcher's menu holds All projects").toBeNull();
  });

  it("gathers the workspace's links under a Workspace label, including owner connections", async () => {
    const { user } = renderNav([org({ id: "org_1", manage_api_keys: true })], "/o/org_1");
    await user.click(screen.getByRole("button", { name: "Workspace" }));
    const group = screen.getByRole("group", { name: "Workspace" });
    expect(
      within(group)
        .getAllByRole("link")
        .map((l) => [l.textContent, l.getAttribute("href")]),
      "projects and owner settings share the labelled group",
    ).toEqual([
      ["Projects", "/o/org_1"],
      ["Team", "/o/org_1/settings/members"],
      ["Judges", "/o/org_1/judges"],
      ["Billing & usage", "/o/org_1/billing"],
      ["API keys", "/o/org_1/settings/api-keys"],
      ["Agent connections", "/o/org_1/settings/agent-connections"],
    ]);
  });

  it("opens and closes workspace links by keyboard inside a project", async () => {
    const { user } = renderNav([org({ id: "org_1", manage_api_keys: true })], "/p/proj_1");
    const toggle = screen.getByRole("button", { name: "Workspace", expanded: false });
    expect(screen.queryByRole("link", { name: "Team" })).toBeNull();
    await user.tab();
    expect(document.activeElement).toBe(toggle);
    await user.keyboard("{Enter}");
    const group = screen.getByRole("group", { name: "Workspace" });
    expect(
      within(group)
        .getAllByRole("link")
        .map((l) => l.textContent),
      "owner settings stay reachable, set apart from the project's pages",
    ).toEqual(["Team", "Judges", "Billing & usage", "API keys", "Agent connections"]);
    await user.keyboard(" ");
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("link", { name: "Team" })).toBeNull();
  });

  it("lets a member reach workspace billing from inside a project", async () => {
    const { user } = renderNav([org({ id: "org_1" })], "/p/proj_1");
    await user.click(screen.getByRole("button", { name: "Workspace" }));
    const group = screen.getByRole("group", { name: "Workspace" });
    expect(
      within(group).getByRole("link", { name: "Billing & usage" }).getAttribute("href"),
      "members can inspect their workspace balance",
    ).toBe("/o/org_1/billing");
  });

  it("marks only billing current on the billing page", () => {
    renderNav([org({ id: "org_1" })], "/o/org_1/billing");
    expect(screen.getByRole("button", { name: "Workspace", expanded: true })).toBeTruthy();
    expect(
      screen.getAllByRole("link", { current: "page" }).map((link) => link.textContent),
      "the sidebar identifies the open page",
    ).toEqual(["Billing & usage"]);
  });

  it("renders nothing when the user's organisations could not be loaded", async () => {
    // The screen beside the sidebar reports the failure; the sidebar itself just has no links to show.
    const api = fakeApi({ "GET /api/me": () => failure(500, "The database is unavailable.") });
    renderWithProviders(<WorkspaceNav />);
    await waitFor(() => expect(api.calls, "the organisations were asked for").toHaveLength(1));
    expect(screen.queryAllByRole("link"), "no links without organisations").toHaveLength(0);
    expect(screen.queryByRole("alert"), "the failure is not repeated in the sidebar").toBeNull();
  });
});
