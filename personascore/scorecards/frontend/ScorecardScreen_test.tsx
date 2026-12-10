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
      title: "Can I verify the claim?",
      weight: 1,
      anchors: [
        { score: 0, text: "No evidence." },
        { score: 100, text: "A checkable source." },
      ],
    },
    {
      id: "promise",
      title: "Is the benefit clear?",
      weight: 1,
      anchors: [
        { score: 0, text: "No benefit." },
        { score: 100, text: "A clear outcome." },
      ],
    },
  ],
};
const path = "/p/proj_1/scorecards/card_1";

type User = Awaited<ReturnType<typeof renderScreens>>["user"];

/** Open the header's menu of the card's upkeep and return the item named `name`. */
async function menuItem(user: User, name: string) {
  await user.click(await screen.findByRole("button", { name: "More scorecard actions" }));
  return screen.findByRole("menuitem", { name });
}
const apiPath = "/api/projects/proj_1/scorecards/card_1";
const revisions = "/api/projects/proj_1/scorecards/scl_1/revisions";

it("shows stored anchors and discards edits when cancelled", async () => {
  const api = fakeApi({ [`GET ${apiPath}`]: () => json(card) });
  const { user } = await renderScreens(scorecardsScreens, path);
  expect(await screen.findByText("A checkable source.")).toBeTruthy();
  await user.click(await menuItem(user, "Rename"));
  await user.type(screen.getByRole("textbox", { name: "Name" }), " draft");
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.getByRole("button", { name: /Can I verify the claim.*50%/ })).toBeTruthy();
  expect(api.sent("POST", revisions)).toHaveLength(0);
});

it("heads the page with the card's avatar beside its name, or its initials, as a persona's portrait heads its profile", async () => {
  let drawn = false;
  fakeApi({ [`GET ${apiPath}`]: () => json({ ...card, avatar: drawn ? AVATAR : null }) });
  const first = await renderScreens(scorecardsScreens, path);
  const waiting = await screen.findByRole("heading", { level: 1, name: "First impression" });
  const hero = () => waiting.closest(".scorecard-hero");
  expect(
    hero()?.querySelector('.scorecard-avatar[data-size="hero"][data-initials]')?.textContent,
    "initials until it is drawn",
  ).toBe("FI");
  expect(waiting.querySelector(".scorecard-avatar"), "the heading reads as the name alone").toBeNull();
  first.unmount();
  drawn = true;
  await renderScreens(scorecardsScreens, path);
  const heading = await screen.findByRole("heading", { level: 1, name: "First impression" });
  expect(
    heading.closest(".scorecard-hero")?.querySelector('img.scorecard-avatar[data-size="hero"]')?.getAttribute("src"),
    "then the card's own picture",
  ).toBe(AVATAR);
});

it("opens the new revision after renaming", async () => {
  const next = {
    ...card,
    revision_number: 2,
    scorecard_revision_id: "card_2",
    current_revision_id: "card_2",
    url_segment: "card_2",
  };
  const api = fakeApi({
    [`GET ${apiPath}`]: () => json(card),
    [`POST ${revisions}`]: () => json(next),
    ["GET " + apiPath.replace("card_1", "card_2")]: () => json(next),
  });
  const { user } = await renderScreens(scorecardsScreens, path);
  await user.click(await menuItem(user, "Rename"));
  const name = screen.getByRole("textbox", { name: "Name" });
  await user.clear(name);
  await user.type(name, "New name");
  await user.click(screen.getByRole("button", { name: "Save name" }));
  expect(await screen.findByText("Revision 2")).toBeTruthy();
  expect(api.sent("POST", revisions)[0]?.body).toEqual({ name: "New name", base_scorecard_revision_id: "card_1" });
});

it("preserves the draft when another editor saves first", async () => {
  let current = card.scorecard_revision_id;
  fakeApi({
    [`GET ${apiPath}`]: () => json({ ...card, current_revision_id: current }),
    [`POST ${revisions}`]: () => {
      current = "card_2";
      return failure(409, "A newer revision is available.");
    },
  });
  const { user } = await renderScreens(scorecardsScreens, path);
  await user.click(await menuItem(user, "Rename"));
  const name = screen.getByRole("textbox", { name: "Name" });
  await user.clear(name);
  await user.type(name, "My draft.");
  await user.click(screen.getByRole("button", { name: "Save name" }));
  expect((await screen.findByRole("alert")).textContent).toBe("A newer revision is available.");
  expect((await screen.findByRole("link", { name: "Open current scorecard" })).getAttribute("href")).toBe(
    "/p/proj_1/scorecards/card_2",
  );
  expect(screen.getByDisplayValue("My draft.")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("button", { name: "More scorecard actions" })).toBeNull();
});

it("recovers a failed card read through the retry action", async () => {
  let available = false;
  fakeApi({ [`GET ${apiPath}`]: () => (available ? json(card) : failure(404, "Unavailable.")) });
  const { user } = await renderScreens(scorecardsScreens, path);
  await screen.findByText("Scorecard could not be loaded");
  available = true;
  await user.click(screen.getByRole("button", { name: /retry|try again/i }));
  expect(await screen.findByRole("button", { name: "More scorecard actions" })).toBeTruthy();
});

it("keeps rubric controls out of the rename form", async () => {
  fakeApi({ [`GET ${apiPath}`]: () => json(card) });
  const { user } = await renderScreens(scorecardsScreens, path);
  const regenerate = await menuItem(user, "Regenerate");
  expect(regenerate.getAttribute("href")).toContain("regenerate=card_1");
  await user.click(await screen.findByRole("menuitem", { name: "Rename" }));
  expect(screen.queryByRole("textbox", { name: /Question|Weight|What it measures/ })).toBeNull();
  await user.clear(screen.getByRole("textbox", { name: "Name" }));
  const save = screen.getByRole("button", { name: "Save name" });
  expect(save.hasAttribute("disabled") || save.getAttribute("aria-disabled") === "true").toBe(true);
});

it("shows Score a page as the header's one button and keeps the card's upkeep in a menu beside it", async () => {
  fakeApi({ [`GET ${apiPath}`]: () => json(card) });
  const { user } = await renderScreens(scorecardsScreens, path);
  await screen.findByRole("button", { name: "Score a page" });
  const header = screen.getByRole("heading", { level: 1 }).closest(".screen-head") as HTMLElement;
  expect(
    within(header)
      .getAllByRole("button")
      .map((button) => button.textContent || button.getAttribute("aria-label")),
  ).toEqual(["More scorecard actions", "Score a page"]);
  await user.click(screen.getByRole("button", { name: "More scorecard actions" }));
  expect(screen.getAllByRole("menuitem").map((item) => item.textContent)).toEqual(["Rename", "Regenerate", "Archive"]);
});

it("shows the card's name, purpose and judges", async () => {
  fakeApi({ [`GET ${apiPath}`]: () => json({ ...card, name: "Pricing", description: "Is the price plain?" }) });
  await renderScreens(scorecardsScreens, path);
  expect(await screen.findByRole("heading", { name: "Pricing" })).toBeTruthy();
  expect(screen.getByText("Is the price plain?")).toBeTruthy();
  expect(screen.getByText("Founder")).toBeTruthy();
});

it("archives the scorecard without changing the revision", async () => {
  const archived = { ...card, archived: true };
  const api = fakeApi({
    [`GET ${apiPath}`]: () => json(card),
    [`POST ${apiPath.replace("card_1", "scl_1")}/archive`]: () => json(archived),
  });
  const { user } = await renderScreens(scorecardsScreens, path);
  await user.click(await menuItem(user, "Archive"));
  expect(await screen.findByText(/Archived/)).toBeTruthy();
  expect(screen.getByText(/Revision 1/)).toBeTruthy();
  expect(await menuItem(user, "Restore"), "the archived revision offers the way back").toBeTruthy();
  expect(api.sent("POST", apiPath.replace("card_1", "scl_1") + "/archive")[0]?.body).toEqual({ archived: true });
});

it("shows a committee card's committee by name with its members", async () => {
  const judged = {
    ...card,
    authoring_source: { kind: "committee" as const, persona_ids: [], committee_id: "com_1" },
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
    ["Criteria", "true"],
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
      json({ maximum_credits: "2", shortfall_credits: "0", standard_credits: "2", premium_credits: "6" }),
    "GET /api/projects/proj_1/score-runs?scorecard_id=scl_1": () => json([]),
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
    "GET /api/projects/proj_1/score-runs?scorecard_id=scl_1": () => json([]),
  });
  const { user } = await renderScreens(scorecardsScreens, path + "?tab=history");
  await screen.findByText("No pages scored with this scorecard yet");
  await user.click(await menuItem(user, "Rename"));
  expect(await screen.findByRole("button", { name: "Save name" })).toBeTruthy();
});
