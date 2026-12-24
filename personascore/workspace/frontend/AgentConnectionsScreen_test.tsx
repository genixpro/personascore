// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** An owner can find the hosted URL before connecting a client, and revokes a connected agent only after confirming. */
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { workspaceScreens } from "./screens";

it("shows the hosted connection URL when the workspace has no connected agents", async () => {
  fakeApi({
    "GET /api/workspaces/workspace_1/agent-connections": () =>
      json({ endpoint: "https://canonical.example/api/mcp", connections: [] }),
  });
  await renderScreens(workspaceScreens, "/w/workspace_1/settings/agent-connections");
  expect(await screen.findByText("https://canonical.example/api/mcp")).toBeTruthy();
  expect(screen.getByText("No agents connected yet.")).toBeTruthy();
  const guide = screen.getByRole("link", { name: "Setup guide (opens in a new tab)" });
  expect(guide.getAttribute("href")).toBe("https://personascore.app/docs/agents/");
  expect(guide.getAttribute("target")).toBe("_blank");
});

it("asks before revoking an agent's access, and revokes only once confirmed", async () => {
  const agent = {
    id: "key_agent",
    workspace_id: "workspace_1",
    project_id: null,
    name: "Coding agent",
    grants: ["read"],
    created_by: "owner",
    expires_at: "2099-01-01T00:00:00Z",
  };
  const { calls } = fakeApi({
    "GET /api/workspaces/workspace_1/agent-connections": () =>
      json({ endpoint: "https://canonical.example/api/mcp", connections: [agent] }),
    "GET /api/workspaces/workspace_1/projects": () => json([]),
    "DELETE /api/workspaces/workspace_1/agent-connections/key_agent": () => new Response(null, { status: 204 }),
  });
  const { user } = await renderScreens(workspaceScreens, "/w/workspace_1/settings/agent-connections");
  await user.click(await screen.findByRole("button", { name: "Revoke access" }));
  const dialog = screen.getByRole("alertdialog", { name: "Revoke Coding agent?" });
  expect(calls.some((c) => c.method === "DELETE")).toBe(false);
  await user.click(within(dialog).getByRole("button", { name: "Revoke access" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
});

it("shows expired access and keeps its project identifiable when the project list fails", async () => {
  fakeApi({
    "GET /api/workspaces/workspace_1/agent-connections": () =>
      json({
        endpoint: "https://canonical.example/api/mcp",
        connections: [
          {
            id: "key_expired",
            project_id: "proj_one",
            name: "Expired agent",
            grants: ["read"],
            expires_at: "2020-01-01T00:00:00Z",
          },
        ],
      }),
    "GET /api/workspaces/workspace_1/projects": () => failure(403, "Could not load the list."),
  });
  await renderScreens(workspaceScreens, "/w/workspace_1/settings/agent-connections");
  expect(await screen.findByText("Expired", { exact: true })).toBeTruthy();
  expect(screen.getByText(/proj_one/)).toBeTruthy();
});

it("clears a failed revoke attempt on reopening confirmation", async () => {
  const agent = { id: "key_agent", name: "Coding agent", grants: [], expires_at: "2099-01-01T00:00:00Z" };
  fakeApi({
    "GET /api/workspaces/workspace_1/agent-connections": () =>
      json({ endpoint: "https://canonical.example/api/mcp", connections: [agent] }),
    "DELETE /api/workspaces/workspace_1/agent-connections/key_agent": () => failure(503, "Could not revoke."),
  });
  const { user } = await renderScreens(workspaceScreens, "/w/workspace_1/settings/agent-connections");
  await user.click(await screen.findByRole("button", { name: "Revoke access" }));
  const dialog = within(screen.getByRole("alertdialog"));
  await user.click(dialog.getByRole("button", { name: "Revoke access" }));
  expect(await dialog.findByText("Could not revoke.")).toBeTruthy();
  await user.click(dialog.getByRole("button", { name: "Cancel" }));
  await user.click(screen.getByRole("button", { name: "Revoke access" }));
  expect(within(screen.getByRole("alertdialog")).queryByText("Could not revoke.")).toBeNull();
});
