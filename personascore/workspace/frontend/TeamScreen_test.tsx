// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Team actions through the workspace screen with a signed HTTP client double. */
import { screen, waitFor, within } from "@testing-library/react";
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
it("invites from the list's first row and keeps a failed email's link to copy", async () => {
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
  const list = await screen.findByRole("list", { name: "Team" });
  expect(screen.queryByRole("textbox"), "no form is open on arrival").toBeNull();
  const [first] = within(list).getAllByRole("listitem");
  await user.click(within(first).getByRole("button", { name: "Invite a teammate" }));
  const dialog = screen.getByRole("dialog", { name: "Invite a teammate" });
  await user.type(within(dialog).getByLabelText("Teammate email"), invite.email);
  await user.click(within(dialog).getByRole("button", { name: "Send invitation" }));
  expect(await within(list).findByRole("button", { name: "Copy invitation link" })).toBeTruthy();
  expect(screen.queryByRole("dialog"), "the invitation exists, so the dialog is done").toBeNull();
  expect(within(list).getByText("Email failed")).toBeTruthy();
  expect(screen.getByText(/Email could not be sent/)).toBeTruthy();
});
it("keeps the dialog and the typed address when an invitation is refused", async () => {
  fakeApi({
    ["GET " + path]: () => json(roster),
    ["POST " + path + "/invitations"]: () => json({ detail: "Ada is already a member." }, 409),
  });
  const { user } = await renderScreens(workspaceScreens, route);
  await user.click(await screen.findByRole("button", { name: "Invite a teammate" }));
  await user.type(screen.getByLabelText("Teammate email"), "ada@example.org{Enter}");
  const dialog = screen.getByRole("dialog");
  expect((await within(dialog).findByRole("alert")).textContent).toContain("Ada is already a member.");
  expect(within(dialog).getByLabelText<HTMLInputElement>("Teammate email").value).toBe("ada@example.org");
});
it("promotes a member only after the owner confirms the new authority", async () => {
  const { sent } = fakeApi({
    ["GET " + path]: () => json(roster),
    ["PATCH " + path + "/members/two"]: () => new Response(null, { status: 204 }),
  });
  const { user } = await renderScreens(workspaceScreens, route);
  await user.click(await screen.findByRole("button", { name: "Actions for Ada" }));
  await user.click(screen.getByRole("menuitem", { name: "Make owner" }));
  const dialog = screen.getByRole("dialog", { name: "Make Ada an owner?" });
  expect(within(dialog).getByText(/purchases, API keys/)).toBeTruthy();
  expect(sent("PATCH", path + "/members/two")).toHaveLength(0);
  await user.click(within(dialog).getByRole("button", { name: "Make owner" }));
  expect(sent("PATCH", path + "/members/two")[0]?.body).toEqual({ role: "owner" });
});
it("removes a member from their row's menu after a warning", async () => {
  const { sent } = fakeApi({
    ["GET " + path]: () => json(roster),
    ["DELETE " + path + "/members/two"]: () => new Response(null, { status: 204 }),
  });
  const { user } = await renderScreens(workspaceScreens, route);
  await user.click(await screen.findByRole("button", { name: "Actions for Ada" }));
  await user.click(screen.getByRole("menuitem", { name: "Remove member" }));
  const dialog = screen.getByRole("alertdialog", { name: "Remove Ada?" });
  expect(sent("DELETE", path + "/members/two")).toHaveLength(0);
  await user.click(within(dialog).getByRole("button", { name: "Remove member" }));
  expect(sent("DELETE", path + "/members/two")).toHaveLength(1);
});
it("revokes a pending invitation from the same list", async () => {
  const invite = { email: "sam@example.org", token: "sam-link", delivery: "sent" };
  const { sent } = fakeApi({
    ["GET " + path]: () => json({ ...roster, invitations: [invite] }),
    ["DELETE " + path + "/invitations/sam-link"]: () => new Response(null, { status: 204 }),
  });
  const { user } = await renderScreens(workspaceScreens, route);
  const list = await screen.findByRole("list", { name: "Team" });
  expect(within(list).getByText("Invited")).toBeTruthy();
  await user.click(within(list).getByRole("button", { name: "Actions for sam@example.org" }));
  await user.click(screen.getByRole("menuitem", { name: "Revoke invitation" }));
  await user.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Revoke invitation" }));
  expect(sent("DELETE", path + "/invitations/sam-link")).toHaveLength(1);
});
it("tells the last owner to promote someone only when there is someone to promote", async () => {
  let members = roster.members;
  fakeApi({ ["GET " + path]: () => json({ ...roster, members }) });
  const first = await renderScreens(workspaceScreens, route);
  expect(await screen.findByText(/Make someone else an owner/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Actions for Founder" })).toBeNull();
  first.unmount();
  members = roster.members.slice(0, 1);
  await renderScreens(workspaceScreens, route);
  expect(await screen.findByText("Founder (you)")).toBeTruthy();
  expect(screen.queryByText(/Make someone else an owner/)).toBeNull();
});
it("renames the workspace in a dialog that starts with its current name", async () => {
  const { sent } = fakeApi({
    ["GET " + path]: () => json(roster),
    ["PATCH " + path]: () => new Response(null, { status: 204 }),
  });
  const { user } = await renderScreens(workspaceScreens, route);
  await user.click(await screen.findByRole("button", { name: "Rename workspace" }));
  const field = screen.getByLabelText<HTMLInputElement>("Workspace name");
  expect(field.value).toBe("Product team");
  await user.clear(field);
  await user.type(field, "Launch team{Enter}");
  expect(sent("PATCH", path)[0]?.body).toEqual({ name: "Launch team" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});
it("lets members view the roster and leave, without owner actions", async () => {
  fakeApi({ ["GET " + path]: () => json({ ...roster, user_id: "two", owner: false }) });
  await renderScreens(workspaceScreens, route);
  expect(await screen.findByText(/Ada \(you\)/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Leave workspace" })).toBeTruthy();
  for (const name of ["Invite a teammate", "Rename workspace", "Actions for Founder"])
    expect(screen.queryByRole("button", { name })).toBeNull();
});
