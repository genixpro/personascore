// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** The owner sees the receiving client and explicitly chooses extra permissions before granting access. */
import { screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { workspaceScreens } from "./screens";
import { me, workspace, project } from "./workspace_testing";

it("defaults to project read access and removes creation permission when the owner narrows the grant", async () => {
  const path = "/api/workspaces/workspace_1/agent-connections";
  const { calls } = fakeApi({
    "GET /api/agent-consent/ticket": () => json({ name: "Coding agent", callback: "https://agent.example/callback" }),
    "GET /api/me": () => json(me([workspace({ manage_api_keys: true })])),
    "GET /api/workspaces/workspace_1/projects": () => json([project({ id: "proj_1", name: "Release review" })]),
    ["POST " + path]: () => failure(404, "This connection request has expired."),
  });
  const { user } = await renderScreens(workspaceScreens, "/agent-consent?request=ticket");
  await screen.findByRole("heading", { name: "Connect Coding agent" });
  const approve = await screen.findByRole("button", { name: "Approve connection" });
  expect(approve.hasAttribute("disabled")).toBe(true);
  expect(screen.queryByRole("checkbox", { name: "Create projects" })).toBeNull();
  expect(screen.queryByRole("checkbox", { name: "Manage workspace members and invitations" })).toBeNull();
  await user.click(screen.getByRole("button", { name: /Project access/ }));
  await user.click(await screen.findByRole("option", { name: "All workspace projects" }));
  await user.click(screen.getByRole("checkbox", { name: "Create projects" }));
  await user.click(screen.getByRole("checkbox", { name: "Manage workspace members and invitations" }));
  await user.click(screen.getByRole("button", { name: /Project access/ }));
  await user.click(await screen.findByRole("option", { name: "Release review" }));
  await user.click(approve);
  expect(await screen.findByText("This connection request has expired.")).toBeTruthy();
  expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({
    ticket: "ticket",
    project_id: "proj_1",
    workspace_wide: false,
    grants: ["read"],
  });
});
