// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * A scorecard revision through its registered route: read-only questions, rename conflicts, archiving and retry.
 */
import { screen, within } from "@testing-library/react";
import { it, expect } from "vitest";
import { fakeApi, json, failure } from "@/general/frontend/backend_api/api_testing";
import type { CardDetail } from "@/general/frontend/backend_api/types";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { AVATAR, cardDetail } from "./scorecards_testing";
import { scorecardsScreens } from "./screens";

const card: CardDetail = {
  ...cardDetail(),
  criteria_count: 2,
  criteria: [
    {
      id: "proof",
      question: "Can I verify the claim?",
      weight: 1,
      anchors: [
        { score: 0, text: "No evidence." },
        { score: 100, text: "A checkable source." },
      ],
    },
    {
      id: "promise",
      question: "Is the benefit clear?",
      weight: 1,
      anchors: [
        { score: 0, text: "No benefit." },
        { score: 100, text: "A clear outcome." },
      ],
    },
  ],
};
const path = "/p/proj_1/scorecards/card_1";
const apiPath = "/api/projects/proj_1/scorecards/card_1";

it("shows stored anchors and discards edits when cancelled", async () => {
  const api = fakeApi({ [`GET ${apiPath}`]: () => json(card) });
  const { user } = await renderScreens(scorecardsScreens, path);
  expect(await screen.findByText("A checkable source.")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Rename scorecard" }));
  await user.type(screen.getByRole("textbox", { name: "Name" }), " draft");
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.getByRole("button", { name: /Can I verify the claim.*50%/ })).toBeTruthy();
  expect(api.sent("POST", apiPath + "/versions")).toHaveLength(0);
});

it("leads the card's name with its avatar, or its initials, without changing how the heading is read", async () => {
  let drawn = false;
  fakeApi({ [`GET ${apiPath}`]: () => json({ ...card, avatar: drawn ? AVATAR : null }) });
  const first = await renderScreens(scorecardsScreens, path);
  const waiting = await screen.findByRole("heading", { level: 1, name: "First impression" });
  expect(waiting.querySelector(".scorecard-avatar[data-initials]")?.textContent, "initials until it is drawn").toBe(
    "FI",
  );
  first.unmount();
  drawn = true;
  await renderScreens(scorecardsScreens, path);
  const heading = await screen.findByRole("heading", { level: 1, name: "First impression" });
  expect(heading.querySelector("img.scorecard-avatar")?.getAttribute("src"), "then the card's own picture").toBe(
    AVATAR,
  );
});

it("opens the new revision after renaming", async () => {
  const next = { ...card, id: "card_2", version: 2, current_id: "card_2" };
  const api = fakeApi({
    [`GET ${apiPath}`]: () => json(card),
    [`POST ${apiPath}/versions`]: () => json(next),
    ["GET " + apiPath.replace("card_1", "card_2")]: () => json(next),
  });
  const { user } = await renderScreens(scorecardsScreens, path);
  await user.click(await screen.findByRole("button", { name: "Rename scorecard" }));
  const name = screen.getByRole("textbox", { name: "Name" });
  await user.clear(name);
  await user.type(name, "New name");
  await user.click(screen.getByRole("button", { name: "Save name" }));
  expect(await screen.findByText("Version 2")).toBeTruthy();
  expect(api.sent("POST", apiPath + "/versions")[0]?.body).toEqual({ name: "New name" });
});

it("preserves the draft when another editor saves first", async () => {
  let current = card.id;
  fakeApi({
    [`GET ${apiPath}`]: () => json({ ...card, current_id: current }),
    [`POST ${apiPath}/versions`]: () => {
      current = "card_2";
      return failure(409, "A newer version is available.");
    },
  });
  const { user } = await renderScreens(scorecardsScreens, path);
  await user.click(await screen.findByRole("button", { name: "Rename scorecard" }));
  const name = screen.getByRole("textbox", { name: "Name" });
  await user.clear(name);
  await user.type(name, "My draft.");
  await user.click(screen.getByRole("button", { name: "Save name" }));
  expect((await screen.findByRole("alert")).textContent).toBe("A newer version is available.");
  expect((await screen.findByRole("link", { name: "Open current scorecard" })).getAttribute("href")).toBe(
    "/p/proj_1/scorecards/card_2",
  );
  expect(screen.getByDisplayValue("My draft.")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("button", { name: "Rename scorecard" })).toBeNull();
});

it("recovers a failed card read through the retry action", async () => {
  let available = false;
  fakeApi({ [`GET ${apiPath}`]: () => (available ? json(card) : failure(404, "Unavailable.")) });
  const { user } = await renderScreens(scorecardsScreens, path);
  await screen.findByText("Scorecard could not be loaded");
  available = true;
  await user.click(screen.getByRole("button", { name: /retry|try again/i }));
  expect(await screen.findByRole("button", { name: "Rename scorecard" })).toBeTruthy();
});

it("keeps rubric controls out of the rename form", async () => {
  fakeApi({ [`GET ${apiPath}`]: () => json(card) });
  const { user } = await renderScreens(scorecardsScreens, path);
  const regenerate = await screen.findByRole("link", { name: "Regenerate scorecard" });
  expect(regenerate.getAttribute("href")).toContain("regenerate=card_1");
  await user.click(screen.getByRole("button", { name: "Rename scorecard" }));
  expect(screen.queryByRole("textbox", { name: /Question|Weight|What it measures/ })).toBeNull();
  await user.clear(screen.getByRole("textbox", { name: "Name" }));
  const save = screen.getByRole("button", { name: "Save name" });
  expect(save.hasAttribute("disabled") || save.getAttribute("aria-disabled") === "true").toBe(true);
});

it("shows the card's name, purpose and judges", async () => {
  fakeApi({ [`GET ${apiPath}`]: () => json({ ...card, name: "Pricing", description: "Is the price plain?" }) });
  await renderScreens(scorecardsScreens, path);
  expect(await screen.findByRole("heading", { name: "Pricing" })).toBeTruthy();
  expect(screen.getByText("Is the price plain?")).toBeTruthy();
  expect(screen.getByText("Founder")).toBeTruthy();
});

it("archives the card as a new revision", async () => {
  const archived = { ...card, id: "card_2", version: 2, current_id: "card_2", archived: true };
  const api = fakeApi({
    [`GET ${apiPath}`]: () => json(card),
    [`POST ${apiPath}/archive`]: () => json(archived),
    ["GET " + apiPath.replace("card_1", "card_2")]: () => json(archived),
  });
  const { user } = await renderScreens(scorecardsScreens, path);
  await user.click(await screen.findByRole("button", { name: "Archive scorecard" }));
  expect(await screen.findByRole("button", { name: "Restore scorecard" })).toBeTruthy();
  expect(screen.getByText(/Archived/)).toBeTruthy();
  expect(api.sent("POST", apiPath + "/archive")[0]?.body).toEqual({ archived: true });
});

it("shows a committee card's committee by name with its members", async () => {
  const judged = {
    ...card,
    source: { kind: "committee" as const, persona_ids: [], committee_id: "com_1" },
    committee_name: "Procurement",
    source_personas: [{ persona_id: "per_2", name: "CFO", color: "teal" as const, character: null }],
  };
  fakeApi({ [`GET ${apiPath}`]: () => json(judged) });
  await renderScreens(scorecardsScreens, path);
  expect(await screen.findByText("Procurement:")).toBeTruthy();
  expect(screen.getByText("CFO")).toBeTruthy();
});

it("opens on the card's questions, with Score and History as its other tabs", async () => {
  fakeApi({ [`GET ${apiPath}`]: () => json(card) });
  await renderScreens(scorecardsScreens, path);
  const tabs = await screen.findByRole("tablist", { name: "Scorecard sections" });
  expect(
    Array.from(tabs.querySelectorAll('[role="tab"]')).map((t) => [t.textContent, t.getAttribute("aria-selected")]),
    "Questions first and open",
  ).toEqual([
    ["Questions", "true"],
    ["Score", "false"],
    ["History", "false"],
  ]);
  expect(screen.getByRole("button", { name: /Can I verify the claim/ })).toBeTruthy();
  expect(
    within(screen.getByRole("navigation", { name: "Breadcrumb" }))
      .getByRole("link", { name: "Scoring" })
      .getAttribute("href"),
  ).toBe("/p/proj_1/scorecards");
});

it("moves to the Score tab from the header's Score a page, and keeps the tab in the address", async () => {
  fakeApi({
    [`GET ${apiPath}`]: () => json(card),
    "GET /api/projects/proj_1": () => failure(404, "Not needed here."),
    "POST /api/projects/proj_1/billing/quote": () =>
      json({ maximum: 2, shortfall: 0, standard_scores: 2, premium_scores: 6 }),
    "GET /api/projects/proj_1/score-runs?scorecard=card_1": () => json([]),
  });
  const { user, address } = await renderScreens(scorecardsScreens, path + "?url=https%3A%2F%2Fa.example");
  await user.click(await screen.findByRole("button", { name: "Score a page" }));
  expect(await screen.findByRole("button", { name: "Start scoring" })).toBeTruthy();
  expect(address(), "the tab joins the page it was sent").toBe(path + "?url=https%3A%2F%2Fa.example&tab=score");
  expect(screen.queryByRole("button", { name: "Score a page" }), "no button for the tab already open").toBeNull();
});

it("returns to the questions to edit from another tab", async () => {
  fakeApi({
    [`GET ${apiPath}`]: () => json(card),
    "GET /api/projects/proj_1/score-runs?scorecard=card_1": () => json([]),
  });
  const { user } = await renderScreens(scorecardsScreens, path + "?tab=history");
  await screen.findByText("No pages scored with this scorecard yet");
  await user.click(screen.getByRole("button", { name: "Rename scorecard" }));
  expect(await screen.findByRole("button", { name: "Save name" })).toBeTruthy();
});
