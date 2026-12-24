// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Exercise credential creation, one-time delivery, rotation and revocation through the owner's screen. */
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { workspaceScreens } from "./screens";
import { project } from "./workspace_testing";

const path = "/api/workspaces/workspace_1/api-keys";
const key = {
  id: "key_ci",
  workspace_id: "workspace_1",
  project_id: "proj_1",
  name: "CI",
  grants: ["read"],
  created_by: "owner",
  expires_at: "2099-01-01T00:00:00Z",
};

it("defaults to a project read key and shows its secret only until dismissed", async () => {
  let created = false;
  const { calls } = fakeApi({
    ["GET " + path]: () => json(created ? [key] : []),
    ["POST " + path]: () => {
      created = true;
      return json({ key, secret: "one-time-test-value" }, 201);
    },
    "GET /api/workspaces/workspace_1/projects": () => json([project({ id: "proj_1", name: "Release review" })]),
  });
  const { user } = await renderScreens(workspaceScreens, "/w/workspace_1/settings/api-keys");
  await user.type(await screen.findByRole("textbox", { name: "Integration name" }), "CI");
  await user.click(screen.getByRole("button", { name: /Access/ }));
  await user.click(await screen.findByRole("option", { name: "Release review" }));
  screen.getByRole("button", { name: "Create key" }).focus();
  await user.keyboard("{Enter}");
  const heading = await screen.findByRole("heading", { name: "Save your new key" });
  expect(document.activeElement).toBe(heading);
  await user.tab();
  expect(document.activeElement).toBe(screen.getByDisplayValue("one-time-test-value"));
  await user.tab();
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Copy key" }));
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({
    name: "CI",
    project_id: "proj_1",
    workspace_wide: false,
    grants: ["read"],
    expires_in_days: 90,
  });
  await user.click(screen.getByRole("button", { name: "Hide secret" }));
  expect(screen.queryByDisplayValue("one-time-test-value")).toBeNull();
});

it("keeps the existing key usable until its owner confirms revocation", async () => {
  let revoked = false;
  const { calls } = fakeApi({
    ["GET " + path]: () =>
      json([{ ...key, revoked_at: revoked ? "2026-12-08T12:00:00Z" : null, revoked_by: revoked ? "owner" : null }]),
    ["POST " + path + "/key_ci/rotate"]: () =>
      json({ key: { ...key, id: "key_new", replaces: key.id }, secret: "replacement" }),
    ["DELETE " + path + "/key_ci"]: () => {
      revoked = true;
      return new Response(null, { status: 204 });
    },
    "GET /api/workspaces/workspace_1/projects": () => json([]),
  });
  const { user } = await renderScreens(workspaceScreens, "/w/workspace_1/settings/api-keys");
  (await screen.findByRole("button", { name: "Issue replacement" })).focus();
  await user.keyboard("{Enter}");
  const heading = await screen.findByRole("heading", { name: "Save your new key" });
  expect(document.activeElement).toBe(heading);
  expect(await screen.findByDisplayValue("replacement")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Revoke key" }));
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(calls.some((c) => c.method === "DELETE")).toBe(false);
  await user.click(screen.getByRole("button", { name: "Revoke key" }));
  await user.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Revoke key" }));
  await waitFor(() => expect(screen.getByText(/Revoked by owner/)).toBeTruthy());
});

it("shows a failed revocation inside the open confirmation so the owner can retry", async () => {
  fakeApi({
    ["GET " + path]: () => json([key]),
    ["DELETE " + path + "/key_ci"]: () => failure(503, "Revocation unavailable. Try again."),
    "GET /api/workspaces/workspace_1/projects": () => json([]),
  });
  const { user } = await renderScreens(workspaceScreens, "/w/workspace_1/settings/api-keys");
  await user.click(await screen.findByRole("button", { name: "Revoke key" }));
  const dialog = within(screen.getByRole("alertdialog"));
  await user.click(dialog.getByRole("button", { name: "Revoke key" }));
  expect((await dialog.findByRole("alert")).textContent).toContain("Revocation unavailable. Try again.");
  await user.click(dialog.getByRole("button", { name: "Cancel" }));
  await user.click(screen.getByRole("button", { name: "Revoke key" }));
  expect(within(screen.getByRole("alertdialog")).queryByRole("alert")).toBeNull();
});

it("opens the server-rendered developer guide in a separate tab", async () => {
  fakeApi({
    ["GET " + path]: () => json([]),
    "GET /api/workspaces/workspace_1/projects": () => json([]),
  });
  await renderScreens(workspaceScreens, "/w/workspace_1/settings/api-keys");
  const guide = await screen.findByRole("link", { name: "Developer guide (opens in a new tab)" });
  expect(guide.getAttribute("href")).toBe("https://personascore.app/docs/");
  expect(guide.getAttribute("target")).toBe("_blank");
});

it("explains when the signed-in account cannot manage keys", async () => {
  fakeApi({
    ["GET " + path]: () => failure(403, "A workspace owner must manage API keys."),
    "GET /api/workspaces/workspace_1/projects": () => json([]),
  });
  await renderScreens(workspaceScreens, "/w/workspace_1/settings/api-keys");
  expect(await screen.findByText("A workspace owner must manage API keys.")).toBeTruthy();
});
