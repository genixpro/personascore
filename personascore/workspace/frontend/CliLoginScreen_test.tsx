// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { workspaceScreens } from "./screens";
import { me } from "./workspace_testing";

it("requests a terminal code only after the account holder approves", async () => {
  const { calls } = fakeApi({
    "GET /api/me": () => json(me([])),
    "POST /api/cli/approve": () => failure(403, "Please sign in again"),
  });
  const challenge = "x".repeat(43);
  const { user } = await renderScreens(
    workspaceScreens,
    `/cli-login?port=43210&challenge=${challenge}&state=${challenge}`,
  );
  const approve = await screen.findByRole("button", { name: "Connect terminal" });
  expect(calls.some((call) => call.method === "POST")).toBe(false);
  await user.click(approve);
  expect(await screen.findByText("Please sign in again")).toBeTruthy();
  expect(calls.find((call) => call.method === "POST")?.body).toEqual({ challenge });
});
