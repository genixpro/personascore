// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Email-bound joins preserve the invitation until the recipient explicitly accepts. */
import { screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { fakeApi, json, failure } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { workspaceScreens } from "./screens";

const session = vi.hoisted(() => ({
  user_id: "person",
  email: "ada@example.com",
  signOut: vi.fn<() => Promise<void>>(),
  verifyEmail: vi.fn<() => Promise<void>>(),
}));
vi.mock("@/general/frontend/auth/AuthProvider", () => ({ useSession: () => session }));
const workspace = { name: "Product team", workspace_id: "workspace_team" };
const endpoint = "/api/invitations/test";
it("opens the joined workspace only after an explicit acceptance", async () => {
  const { sent } = fakeApi({
    ["GET " + endpoint]: () => json(workspace),
    ["POST " + endpoint]: () => json(workspace),
    "GET /api/workspaces/workspace_team/projects": () => json([]),
  });
  const { user, address } = await renderScreens(workspaceScreens, "/invite/test");
  const join = await screen.findByRole("button", { name: "Join workspace" });
  expect(sent("POST", endpoint)).toHaveLength(0);
  await user.click(join);
  await waitFor(() => expect(address()).toBe("/w/workspace_team"));
});
it("offers a verification email to someone whose mailbox is unverified", async () => {
  fakeApi({ ["GET " + endpoint]: () => failure(403, "Verify your email and sign in again to use this invitation.") });
  const { user } = await renderScreens(workspaceScreens, "/invite/test");
  await user.click(await screen.findByRole("button", { name: "Send verification email" }));
  expect(session.verifyEmail).toHaveBeenCalledOnce();
});
it("lets the recipient switch accounts without accepting a forwarded link", async () => {
  const { sent } = fakeApi({
    ["GET " + endpoint]: () => failure(403, "Sign in with the verified email address that received this invitation."),
  });
  const { user, address } = await renderScreens(workspaceScreens, "/invite/test");
  await user.click(await screen.findByRole("button", { name: "Switch account" }));
  expect(session.signOut).toHaveBeenCalledOnce();
  expect(sent("POST", endpoint)).toHaveLength(0);
  expect(address()).toBe("/invite/test");
});
