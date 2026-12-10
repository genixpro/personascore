// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { workspaceScreens } from "./screens";

const path = "/api/workspaces/workspace_1/judges";
const config = { models: [{ model: "model-a", effort: "medium", repeats: 3 }], criteria_per_call: 1 };
const standard = { id: "standard", name: "Standard", credits_per_scorecard: "1", config };

it("lets an owner preview, save, edit and archive a workspace Judge", async () => {
  let saved = false;
  const api = fakeApi({
    ["GET " + path]: () =>
      json({
        judges: saved
          ? [standard, { ...standard, id: "judge_a", name: "Quick", credits_per_scorecard: "0.375" }]
          : [standard],
        models: { "model-a": ["medium", "high"] },
        owner: true,
        version: "repository",
      }),
    ["POST " + path + "/preview"]: () => json(0.375),
    ["POST " + path]: () => {
      saved = true;
      return json({ id: "judge_a" });
    },
    ["PUT " + path + "/judge_a"]: () => {
      saved = false;
      return json({ id: "judge_a" });
    },
  });
  const { user } = await renderScreens(workspaceScreens, "/w/workspace_1/judges");
  await user.click(await screen.findByRole("button", { name: "Create Judge" }));
  await user.type(screen.getByRole("textbox", { name: "Judge name" }), "Quick");
  await user.click(screen.getByRole("button", { name: "Add model" }));
  await user.click(screen.getByRole("button", { name: "Remove model 1" }));
  await user.click(screen.getByRole("button", { name: /Reasoning/ }));
  await user.click(await screen.findByRole("option", { name: "high" }));
  expect(await screen.findByText("0.375 credits per completed card")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Save Judge" }));
  await user.click(await screen.findByRole("button", { name: "Edit Quick" }));
  await user.clear(screen.getByRole("textbox", { name: "Judge name" }));
  const archive = screen.getByRole("button", { name: "Archive Judge" });
  await user.click(archive);
  const dialog = screen.getByRole("alertdialog", { name: "Archive Quick?" });
  expect(api.sent("PUT", path + "/judge_a")).toHaveLength(0);
  await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(api.sent("PUT", path + "/judge_a")).toHaveLength(0);
  await user.click(archive);
  await user.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Archive Judge" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Archive Judge" })).toBeNull());
  expect(api.sent("POST", path)[0]?.body).toMatchObject({
    name: "Quick",
    config: { models: [{ model: "model-a", effort: "high", repeats: 1 }] },
  });
  expect(api.sent("PUT", path + "/judge_a")[0]?.body).toMatchObject({ name: "Quick", config, archived: true });
});
