// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** An owner can find the hosted URL before connecting a client, and revokes a connected agent only after confirming. */
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { workspaceScreens } from "./screens";

it("shows the hosted connection URL when the workspace has no connected agents", async () => {
  fakeApi({
    "GET /api/orgs/org_1/agent-connections": () =>
      json({ endpoint: "https://canonical.example/api/mcp", connections: [] }),
  });
  await renderScreens(workspaceScreens, "/o/org_1/settings/agent-connections");
  expect(await screen.findByText("https://canonical.example/api/mcp")).toBeTruthy();
  expect(screen.getByText("No agents connected yet.")).toBeTruthy();
});

it("asks before revoking an agent's access, and revokes only once confirmed", async () => {
  const agent = {
    id: "key_agent",
    org_id: "org_1",
    project_id: null,
    name: "Coding agent",
    grants: ["read"],
    created_by: "owner",
    expires_at: "2099-01-01T00:00:00Z",
  };
  const { calls } = fakeApi({
    "GET /api/orgs/org_1/agent-connections": () =>
      json({ endpoint: "https://canonical.example/api/mcp", connections: [agent] }),
    "GET /api/orgs/org_1/projects": () => json([]),
    "DELETE /api/orgs/org_1/agent-connections/key_agent": () => new Response(null, { status: 204 }),
  });
  const { user } = await renderScreens(workspaceScreens, "/o/org_1/settings/agent-connections");
  await user.click(await screen.findByRole("button", { name: "Revoke access" }));
  const dialog = screen.getByRole("alertdialog", { name: "Revoke Coding agent?" });
  expect(calls.some((c) => c.method === "DELETE")).toBe(false);
  await user.click(within(dialog).getByRole("button", { name: "Revoke access" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
});
