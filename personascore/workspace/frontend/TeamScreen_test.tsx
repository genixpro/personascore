// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Team actions through the workspace screen with a signed HTTP client double. */
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { workspaceScreens } from "./screens";

const path = "/api/workspaces/workspace_1/team";
const route = "/w/workspace_1/settings/members";
const roster = {
  user_id: "one",
  name: "Product team",
  owner: true,
  members: [
    { user_id: "one", label: "Founder", role: "owner", email: null },
    { user_id: "two", label: "Ada", role: "member", email: null },
  ],
  invitations: [],
};
it("keeps a failed email invitation available to copy or resend", async () => {
  const invite = { email: "ada@example.org", token: "test-link", delivery: "failed" };
  let sent = false;
  fakeApi({
    ["GET " + path]: () => json({ ...roster, invitations: sent ? [invite] : [] }),
    ["POST " + path + "/invitations"]: () => {
      sent = true;
      return json(invite, 201);
    },
  });
  const { user } = await renderScreens(workspaceScreens, route);
  await user.type(await screen.findByLabelText("Teammate email"), invite.email);
  await user.click(screen.getByRole("button", { name: "Send invitation" }));
  expect(await screen.findByRole("button", { name: "Copy invitation link" })).toBeTruthy();
  expect(screen.getByText(/Email could not be sent/)).toBeTruthy();
});
it("promotes a member only after the owner confirms the new authority", async () => {
  const { sent } = fakeApi({
    ["GET " + path]: () => json(roster),
    ["PATCH " + path + "/members/two"]: () => new Response(null, { status: 204 }),
  });
  const { user } = await renderScreens(workspaceScreens, route);
  await user.click(await screen.findByRole("button", { name: "Make owner" }));
  const dialog = screen.getByRole("alertdialog");
  expect(within(dialog).getByText(/purchases, API keys/)).toBeTruthy();
  expect(sent("PATCH", path + "/members/two")).toHaveLength(0);
  await user.click(within(dialog).getByRole("button", { name: "Make owner" }));
  expect(sent("PATCH", path + "/members/two")[0]?.body).toEqual({ role: "owner" });
});
it("lets members view the roster and leave the team", async () => {
  fakeApi({ ["GET " + path]: () => json({ ...roster, user_id: "two", owner: false }) });
  await renderScreens(workspaceScreens, route);
  expect(await screen.findByText(/Ada \(you\)/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Leave workspace" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Send invitation" })).toBeNull();
});
