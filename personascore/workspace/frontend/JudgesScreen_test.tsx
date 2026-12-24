// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** The Judges page: every Judge drawn as its panel, with the controls only an owner gets. */
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { workspaceScreens } from "./screens";

const path = "/api/workspaces/workspace_1/judges";
const standard = {
  id: "standard",
  name: "Standard",
  credits_per_scorecard: "1",
  config: { models: [{ model: "gpt-6-luna", effort: "medium", repeats: 3 }], criteria_per_call: 1 },
};
const quick = {
  id: "judge_a",
  name: "Quick",
  credits_per_scorecard: null,
  config: { models: [{ model: "openai:operator-model", effort: "xhigh", repeats: 1 }], criteria_per_call: 4 },
};
const library = (change = {}) => ({
  judges: [standard, quick],
  models: { "gpt-6-luna": ["medium", "high"] },
  owner: true,
  version: "benchmark/2026-12-07/abc",
  ...change,
});

const open = async (body: unknown) => {
  fakeApi({ ["GET " + path]: () => json(body) });
  const view = await renderScreens(workspaceScreens, "/w/workspace_1/judges");
  const list = await screen.findByRole("list", { name: "Judges" });
  const card = (name: string) => within(screen.getByRole("heading", { name }).closest("li")!);
  return { ...view, list, card };
};

it("says who scores, how hard they think, how often, and what a card costs", async () => {
  const { card } = await open(library());
  const first = card("Standard");
  expect(first.getByText("GPT-6 Luna")).toBeTruthy();
  expect(first.getByText("Medium")).toBeTruthy();
  expect(first.getByText("3 scores")).toBeTruthy();
  expect(first.getByText("1 criterion per request")).toBeTruthy();
  expect(first.getByText("1").parentElement?.textContent).toBe("1 credit per card");
  const second = card("Quick");
  expect(second.getByText("operator-model"), "an unknown model keeps its own name").toBeTruthy();
  expect(second.getByText("Extra high")).toBeTruthy();
  expect(second.getByText("4 criteria per request")).toBeTruthy();
  expect(second.getByText("Pricing unavailable")).toBeTruthy();
  expect(screen.getByText("Benchmark measured 2026-12-07")).toBeTruthy();
});

it("leads an owner to build a Judge or edit a custom one, and never a built-in", async () => {
  const { card, list, user, address } = await open(library());
  expect(within(list).getByRole("link", { name: "Build a Judge" }).getAttribute("href")).toBe(
    "/w/workspace_1/judges/new/models",
  );
  expect(card("Standard").queryByRole("link")).toBeNull();
  await user.click(card("Quick").getByRole("link", { name: "Edit Quick" }));
  expect(address()).toBe("/w/workspace_1/judges/judge_a/models");
});

it("gives a member the same view without the controls", async () => {
  const { list } = await open(library({ owner: false }));
  expect(within(list).queryAllByRole("link")).toHaveLength(0);
});

it("does not offer to build a Judge when no model can be chosen", async () => {
  await open(library({ models: {} }));
  expect(screen.queryByRole("link", { name: "Build a Judge" })).toBeNull();
});

it("offers another try when the library cannot be read", async () => {
  let answers = 0;
  fakeApi({ ["GET " + path]: () => (answers++ ? json(library()) : failure(422, "No library")) });
  const { user } = await renderScreens(workspaceScreens, "/w/workspace_1/judges");
  await screen.findByText("Judges could not be loaded");
  await user.click(screen.getByRole("button", { name: /again|retry/i }));
  expect(await screen.findByRole("heading", { name: "Standard" })).toBeTruthy();
});
