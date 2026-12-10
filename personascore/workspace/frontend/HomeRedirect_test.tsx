// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The app's root address: a signed-in user lands on their first workspace's projects, and a failure to learn
 * who they are is shown with a retry instead of a blank page. The API is a fake (api_testing.ts).
 */
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { workspaceScreens } from "./screens";
import { me, workspace, project } from "./workspace_testing";

describe("HomeRedirect", () => {
  it("sends the user to the projects of their first workspace", async () => {
    fakeApi({
      "GET /api/me": () =>
        json(me([workspace({ id: "workspace_1" }), workspace({ id: "workspace_2", name: "Acme", personal: false })])),
      "GET /api/workspaces/workspace_1/projects": () => json([project()]),
    });
    const { address } = await renderScreens(workspaceScreens, "/");
    expect(await screen.findByRole("heading", { name: "Projects" }), "the projects screen opened").toBeTruthy();
    expect(address(), "the address is the first workspace's, not the second's").toBe("/w/workspace_1");
  });

  it("shows the failure with a retry when the user's workspaces cannot be loaded", async () => {
    let attempts = 0;
    fakeApi({
      // Fails once, then answers: the retry must ask again rather than reuse the failure.
      "GET /api/me": () => (++attempts === 1 ? failure(500, "The database is unavailable.") : json(me())),
      "GET /api/workspaces/workspace_1/projects": () => json([]),
    });
    const { user, address } = await renderScreens(workspaceScreens, "/");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent, "the server's reason is shown").toContain("The database is unavailable.");
    expect(address(), "a failed lookup does not navigate anywhere").toBe("/");

    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Projects" }), "the retry went through").toBeTruthy();
    expect(address(), "and the redirect then happened").toBe("/w/workspace_1");
  });
});
