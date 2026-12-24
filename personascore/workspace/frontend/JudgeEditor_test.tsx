// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Building and editing a Judge: one question per step over one panel, priced by the server as it changes. */
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { failure, fakeApi, json, type ApiCall } from "@/general/frontend/backend_api/api_testing";
import type { JudgeConfiguration } from "@/general/frontend/backend_api/types";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { workspaceScreens } from "./screens";

const path = "/api/workspaces/workspace_1/judges";
const luna = { model: "gpt-6-luna", effort: "medium", repeats: 3 };
const haiku = { model: "claude-haiku-5-5", effort: "medium", repeats: 1 };
const standard = {
  id: "standard",
  name: "Standard",
  credits_per_scorecard: "1",
  config: { models: [luna], criteria_per_call: 1 },
};
const quick = {
  id: "judge_a",
  name: "Quick",
  revision: 4,
  credits_per_scorecard: "0.4",
  config: { models: [luna, haiku], criteria_per_call: 2 },
};
const models = { "gpt-6-luna": ["medium", "high"], "claude-haiku-5-5": ["low", "medium", "high"] };

/** A server that charges a tenth of a credit per score. */
const price = ({ body }: ApiCall) => {
  const each = (body as JudgeConfiguration).models.map((m) => m.repeats / 10);
  const whole = each.reduce((a, b) => a + b, 0);
  return json({ credits_per_scorecard: String(Number(whole.toFixed(3))), models: each.map(String) });
};

async function open(address: string, routes: Parameters<typeof fakeApi>[0] = {}, library = {}) {
  const api = fakeApi({
    ["GET " + path]: () => json({ judges: [standard, quick], models, owner: true, version: "2026-12-07", ...library }),
    ["POST " + path + "/estimate"]: price,
    ...routes,
  });
  const view = await renderScreens(workspaceScreens, `/w/workspace_1/judges/${address}`);
  return { ...view, api };
}
const row = (name: string) => within(screen.getByRole("listitem", { name }));
const summary = () => within(screen.getByRole("complementary", { name: "Summary" }));
const next = () => screen.getByRole("button", { name: "Next" });

it("walks an owner from Standard's panel to a named Judge, priced at every step", async () => {
  let judges: unknown[] = [standard];
  const { user, api, address } = await open("new", {
    ["GET " + path]: () => json({ judges, models, owner: true, version: "2026-12-07" }),
    ["POST " + path]: () => {
      judges = [standard, quick];
      return json({ id: "judge_a" }, 201);
    },
  });
  await screen.findByRole("heading", { name: "Which models are on the panel?" });
  await user.click(screen.getByRole("button", { name: "Add Claude Haiku 5.5" }));
  expect(await row("Claude Haiku 5.5").findByText("0.1"), "what this model adds").toBeTruthy();
  expect(row("GPT-6 Luna").getByText("0.3")).toBeTruthy();
  expect(summary().getByRole("status").textContent).toMatch(/0\.4\s*credits/);
  expect(summary().getByText("75%"), "three of the four scores").toBeTruthy();

  await user.click(next());
  await screen.findByRole("heading", { name: "How hard should each model think?" });
  const thinking = within(row("Claude Haiku 5.5").getByRole("radiogroup", { name: "Thinking for Claude Haiku 5.5" }));
  await user.click(thinking.getByRole("radio", { name: "High" }));

  await user.click(next());
  await screen.findByRole("heading", { name: "How many times should each model score?" });
  await user.click(screen.getByRole("button", { name: "Increase Scores from Claude Haiku 5.5" }));
  expect(await row("Claude Haiku 5.5").findByText("0.2")).toBeTruthy();
  expect(summary().getByText("5 scores, one average")).toBeTruthy();

  await user.click(next());
  await screen.findByRole("heading", { name: "How many criteria go in one request?" });
  expect(screen.getByText("5 requests per score on a 5-criterion card")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Increase Criteria per request" }));
  expect(screen.getByText("3 requests per score on a 5-criterion card")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Save Judge" }), "a new Judge is saved once named").toBeNull();

  await user.click(next());
  await screen.findByRole("heading", { name: "Name this Judge" });
  const save = screen.getByRole<HTMLButtonElement>("button", { name: "Save Judge" });
  expect(save.disabled, "it needs a name").toBe(true);
  await user.type(screen.getByRole("textbox", { name: "Judge name" }), " Launch ");
  await waitFor(() => expect(save.disabled).toBe(false));
  await user.click(save);
  expect(await screen.findByRole("heading", { name: "Quick" }), "the library is fresh on return").toBeTruthy();
  expect(address()).toBe("/w/workspace_1/judges");
  expect(api.sent("POST", path)[0]?.body).toEqual({
    name: "Launch",
    config: { models: [luna, { model: "claude-haiku-5-5", effort: "high", repeats: 2 }], criteria_per_call: 2 },
    revision: 1,
    archived: false,
  });
});

it("lists thinking levels from least to most, whatever order the server sends", async () => {
  await open("judge_a/thinking", {}, { models: { ...models, "gpt-6-luna": ["medium", "max", "low", "high"] } });
  const choices = within(await screen.findByRole("radiogroup", { name: "Thinking for GPT-6 Luna" }));
  expect(choices.getAllByRole("radio").map((radio) => radio.getAttribute("aria-label"))).toEqual([
    "Low",
    "Medium",
    "High",
    "Maximum",
  ]);
});

it("saves a saved Judge from any step, against the revision that was opened", async () => {
  const { user, api } = await open("judge_a/scores", { ["PUT " + path + "/judge_a"]: () => json({ id: "judge_a" }) });
  await user.click(await screen.findByRole("button", { name: "Decrease Scores from GPT-6 Luna" }));
  const save = screen.getByRole<HTMLButtonElement>("button", { name: "Save Judge" });
  await waitFor(() => expect(save.disabled).toBe(false));
  await user.click(save);
  await waitFor(() =>
    expect(api.sent("PUT", path + "/judge_a")[0]?.body).toMatchObject({
      name: "Quick",
      revision: 4,
      archived: false,
      config: { models: [{ ...luna, repeats: 2 }, haiku] },
    }),
  );
});

it("never saves against the price of an earlier configuration", async () => {
  let answer: () => void = () => {};
  let asked = 0;
  const { user } = await open("judge_a/scores", {
    ["POST " + path + "/estimate"]: (call) =>
      asked++
        ? new Promise<Response>((resolve) => {
            answer = () => resolve(price(call));
          })
        : price(call),
  });
  const save = await screen.findByRole<HTMLButtonElement>("button", { name: "Save Judge" });
  await waitFor(() => expect(save.disabled).toBe(false));
  await user.click(screen.getByRole("button", { name: "Increase Scores from GPT-6 Luna" }));
  expect(save.disabled, "the new price has not arrived").toBe(true);
  answer();
  await waitFor(() => expect(save.disabled).toBe(false));
});

it("opens any step from the strip or from the panel, and puts focus on what is being decided", async () => {
  const { user, address } = await open("new/models");
  const strip = within(await screen.findByRole("navigation", { name: "Judge steps" }));
  await user.click(strip.getByRole("link", { name: /Requests/ }));
  expect(address()).toBe("/w/workspace_1/judges/new/requests");
  expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Criteria per request" }));
  await user.click(row("GPT-6 Luna").getByRole("link", { name: "Change scores for GPT-6 Luna, 3 scores" }));
  expect(address()).toBe("/w/workspace_1/judges/new/scores");
  expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Scores from GPT-6 Luna" }));
});

it("removes a model but never the last one, and stops adding at ten", async () => {
  const { user } = await open("judge_a/models");
  await user.click(await screen.findByRole("button", { name: "Remove Claude Haiku 5.5" }));
  expect(screen.queryByRole("listitem", { name: "Claude Haiku 5.5" })).toBeNull();
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Remove GPT-6 Luna" }).disabled).toBe(true);
  // Nine more make ten.
  const add = screen.getByRole<HTMLButtonElement>("button", { name: "Add GPT-6 Luna" });
  await user.tripleClick(add);
  await user.tripleClick(add);
  await user.tripleClick(add);
  expect(screen.getAllByRole("button", { name: /^Remove GPT-6 Luna/ })).toHaveLength(10);
  expect(add.disabled).toBe(true);
  expect(screen.getByRole("button", { name: "Remove GPT-6 Luna 10" }), "repeated models are told apart").toBeTruthy();
});

it("archives the saved Judge after a confirmation, even with a half-finished draft", async () => {
  const { user, api, address } = await open("judge_a/name", {
    ["PUT " + path + "/judge_a"]: () => json({ id: "judge_a" }),
  });
  await user.clear(await screen.findByRole("textbox", { name: "Judge name" }));
  await user.click(screen.getByRole("button", { name: "Archive" }));
  await user.click(
    within(screen.getByRole("alertdialog", { name: "Archive Quick?" })).getByRole("button", { name: "Cancel" }),
  );
  expect(api.sent("PUT", path + "/judge_a")).toHaveLength(0);
  await user.click(screen.getByRole("button", { name: "Archive" }));
  await user.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Archive Judge" }));
  await waitFor(() => expect(address()).toBe("/w/workspace_1/judges"));
  expect(api.sent("PUT", path + "/judge_a")[0]?.body).toEqual({
    name: "Quick",
    config: quick.config,
    revision: 4,
    archived: true,
  });
});

it("shows why a Judge cannot be priced or saved, and keeps the draft", async () => {
  const retired = { ...quick, config: { ...quick.config, models: [{ ...luna, model: "retired-model" }] } };
  const { user } = await open(
    "judge_a/thinking",
    { ["POST " + path + "/estimate"]: () => failure(422, "Choose a model enabled for custom Judges.") },
    { judges: [standard, retired] },
  );
  expect((await screen.findByRole("alert")).textContent).toContain("Choose a model enabled");
  expect(row("retired-model").getByText("No longer offered")).toBeTruthy();
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Save Judge" }).disabled).toBe(true);
  await user.click(screen.getByRole("link", { name: /Models/ }));
  expect(row("retired-model").getByRole("button", { name: "Remove retired-model" })).toBeTruthy();
});

it("reports a save the server refuses", async () => {
  const { user } = await open("judge_a/name", {
    ["PUT " + path + "/judge_a"]: () => failure(409, "Refresh the Judge library before saving."),
  });
  await user.type(await screen.findByRole("textbox", { name: "Judge name" }), "er{Enter}");
  expect((await screen.findByRole("alert")).textContent).toContain("Refresh the Judge library");
  expect(screen.getByRole<HTMLInputElement>("textbox", { name: "Judge name" }).value).toBe("Quicker");
});

it.each([
  ["a built-in Judge", "standard/models", {}],
  ["a Judge that does not exist", "judge_missing/models", {}],
  ["a member who cannot manage Judges", "judge_a/models", { owner: false }],
  ["a new Judge with no model to choose", "new/models", { models: {} }],
])("returns to the library for %s", async (_case, address, library) => {
  const view = await open(address, {}, library);
  await waitFor(() => expect(view.address()).toBe("/w/workspace_1/judges"));
});

it("starts from a model this deployment offers when Standard's are not", async () => {
  await open("new/models", {}, { models: { "openai:operator-model": ["xhigh"] } });
  expect(await screen.findByRole("listitem", { name: "operator-model" })).toBeTruthy();
  expect(row("operator-model").getByText("Extra high")).toBeTruthy();
});
