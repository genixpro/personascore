// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * One optimization's page: its progress while it works, then the best candidate, how it stands against the
 * founder's own version, what the scorecards said, and every candidate. The claims about which is better are the
 * careful part, so each wording is checked against the outcome the server decided.
 */
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { keys } from "@/general/frontend/backend_api/client";
import type { ContentOptimizationDetailOut } from "@/general/frontend/backend_api/types";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { draftKey, type Draft } from "./OptimizeWizard";
import { candidate, finished, HERO_FIELDS, job, optimization, ownVersion } from "./optimizer_testing";
import { optimizerScreens } from "./screens";

const HERE = "/p/proj_1/improve/optimize/opt_1";
const ONE = "GET /api/projects/proj_1/content-optimizations/opt_1";

async function open(detail: ContentOptimizationDetailOut) {
  fakeApi({ [ONE]: () => json(detail) });
  const rendered = await renderScreens(optimizerScreens, HERE);
  await screen.findByRole("heading", { level: 1, name: detail.name });
  return rendered;
}

afterEach(() => sessionStorage.clear());

describe("OptimizationScreen", () => {
  it("shows progress and the best so far while it works, without calling it the winner", async () => {
    const working = finished({
      ...optimization({ rounds_done: 1, best_candidate_id: "cand_1", best_score: 72 }),
      candidates: [
        candidate({ checks: 1, low: 72, high: 72, gradings: [] }),
        candidate({
          id: "cand_3",
          score: null,
          low: null,
          high: null,
          checks: 0,
          gradings: [],
          content: { headline: "Stop guessing", subheadline: "x" },
        }),
      ],
      outcome: null,
    });
    await open(working);
    expect(screen.getByRole("heading", { name: "Optimizing" })).toBeTruthy();
    expect(screen.getByText("Round 1 of 2: judging 4 candidates")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Best so far" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Optimize again from this one" })).toBeNull();
    expect(screen.queryByText("judged once")).toBeNull();
    expect(screen.getByText("Not judged yet")).toBeTruthy();
    expect(screen.getAllByText("No scorecard has answered yet.").length).toBeGreaterThan(0);
  });

  it("leads with the confirmed best candidate, its score across two judgings and what the scorecards said", async () => {
    await open(finished());
    const best = within(screen.getByRole("heading", { name: "Best candidate" }).closest(".l-panel") as HTMLElement);
    expect(best.getByText("Know your shop's numbers by nine")).toBeTruthy();
    expect(best.getByText("72")).toBeTruthy();
    expect(best.getByText("70–74")).toBeTruthy();
    expect(best.getByText("What it tries: Leads with the daily habit")).toBeTruthy();
    expect(
      best.getByText(
        "It scores 30 points above your version (42). That is more than two judgings of the same content differ by, so the difference is real.",
      ),
    ).toBeTruthy();
    const said = within(screen.getByRole("region", { name: "What the scorecards said about it" }));
    expect(
      said.getByText((_text, el) => el?.textContent === "First impression · Score 72 · first judging"),
    ).toBeTruthy();
    expect(said.getByText((_text, el) => el?.textContent === "First impression · Score 74 · final check")).toBeTruthy();
    expect(said.getAllByText("To improve: Add a figure a shop owner would trust.")).toHaveLength(2);
    // Every candidate, best first, each saying where it came from.
    const all = within(screen.getByRole("region", { name: /^Every candidate/ }));
    const ranked = all.getAllByText(/^\d\. /).map((line) => line.textContent);
    expect(ranked).toEqual([
      "1. Know your shop's numbers by nine",
      "2. Stop guessing what sold",
      "3. Analytics for shops",
    ]);
    expect(all.getByText("Round 1 · Leads with the daily habit · Best")).toBeTruthy();
    expect(all.getByText("Round 2 · Leads with the cost of guessing")).toBeTruthy();
    expect(all.getByText("Your version"), "the founder's version is named, not described").toBeTruthy();
    expect(all.getByText("40–44")).toBeTruthy();
  });

  it.each<[ContentOptimizationDetailOut["outcome"], RegExp]>([
    [
      "within_noise",
      /It scores 30 points above your version \(42\), but two judgings of the same content differ by as much\. Treat the two as equal\./,
    ],
    ["better", /so the difference is real\./],
  ])("words a %s outcome as the server decided it", async (outcome, sentence) => {
    await open(finished({ outcome }));
    expect(screen.getByText(sentence)).toBeTruthy();
  });

  it("says so when the founder's own version scored highest", async () => {
    await open(
      finished({
        best_candidate_id: "cand_own",
        best_score: 80,
        outcome: "not_better",
        candidates: [ownVersion({ score: 80, low: 78, high: 82 }), candidate()],
      }),
    );
    expect(screen.getByRole("heading", { name: "Your version scored highest" })).toBeTruthy();
    expect(screen.getByText("None of the candidates scored above your version.")).toBeTruthy();
    expect(screen.queryByText(/^What it tries/)).toBeNull();
  });

  it("warns that an unconfirmed best rests on one judging, and reports why a run stopped", async () => {
    const stopped = finished({
      final_check_completed: false,
      outcome: null,
      job: job({ state: "failed", error: "The model could not be reached." }),
      candidates: [candidate({ checks: 1 })],
    });
    await open(stopped);
    expect(screen.getByRole("heading", { name: "Best candidate, not confirmed" })).toBeTruthy();
    expect(screen.getByText(/this rests on one judging/)).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toBe(
      "The model could not be reached. Only the judging that was done was charged.",
    );
  });

  it("opens a candidate in full with its scorecards' notes", async () => {
    const { user } = await open(finished());
    await user.click(screen.getByRole("button", { name: "Candidate 2 in full, with the scorecards' notes" }));
    expect(await screen.findByText("Yesterday's sales, sorted.")).toBeTruthy();
    expect(screen.getByText((_text, el) => el?.textContent === "First impression · Score 61")).toBeTruthy();
  });

  it("copies the best candidate as plain text", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve());
    const { user } = await open(finished());
    // user-event installs its own clipboard on setup, so this takes its place after rendering (CopyText_test.tsx).
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    await user.click(screen.getByRole("button", { name: "Copy" }));
    await waitFor(() =>
      expect(writeText).toHaveBeenCalledWith(
        "Headline: Know your shop's numbers by nine\nSubheadline: Set up in an afternoon.",
      ),
    );
  });

  it("starts the next optimization from the best: same format, goal and scorecards, with the best as the version to beat", async () => {
    const { user, address } = await open(finished());
    await user.click(screen.getByRole("button", { name: "Optimize again from this one" }));
    await waitFor(() => expect(address()).toBe("/p/proj_1/improve/optimize/new/goal"));
    const draft = JSON.parse(sessionStorage.getItem(draftKey("proj_1")) ?? "{}") as Draft;
    expect(draft).toMatchObject({
      format_name: "Hero",
      checked: HERO_FIELDS,
      name: "Home page hero",
      goal: "Make a head of product read on.",
      own: true,
      starting: { headline: "Know your shop's numbers by nine", subheadline: "Set up in an afternoon." },
      scorecard_revision_ids: ["card_1"],
      size: "quick",
    });
    expect(screen.getByRole<HTMLInputElement>("textbox", { name: "Headline" }).value).toBe(
      "Know your shop's numbers by nine",
    );
  });

  it("preserves the existing optimization draft unless replacement is confirmed", async () => {
    const saved = JSON.stringify({ source: "blank", name: "Unfinished pricing update" });
    sessionStorage.setItem(draftKey("proj_1"), saved);
    const { user, address } = await open(finished());
    const again = () => screen.getByRole("button", { name: "Optimize again from this one" });
    await user.click(again());
    const dialog = within(screen.getByRole("alertdialog", { name: "Replace your optimization draft?" }));
    await user.click(dialog.getByRole("button", { name: "Cancel" }));
    expect(address()).toBe(HERE);
    expect(sessionStorage.getItem(draftKey("proj_1"))).toBe(saved);
    await user.click(again());
    await user.click(screen.getByRole("button", { name: "Replace draft" }));
    await waitFor(() => expect(address()).toBe("/p/proj_1/improve/optimize/new/goal"));
    expect(sessionStorage.getItem(draftKey("proj_1"))).toContain("Home page hero");
  });

  it("says an optimization could not be found and leads back to the list", async () => {
    fakeApi({ [ONE]: () => failure(404, "That optimization was not found.") });
    await renderScreens(optimizerScreens, HERE);
    expect(await screen.findByText("That optimization was not found.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "All optimizations" }).getAttribute("href")).toBe(
      "/p/proj_1/improve/optimize",
    );
  });

  it("keeps the result readable through a temporary refresh failure, and recovers on retry", async () => {
    let offline = false;
    fakeApi({ [ONE]: () => (offline ? failure(503, "Refresh unavailable.") : json(finished())) });
    const { queryClient, user } = await renderScreens(optimizerScreens, HERE);
    const best = await screen.findByRole("heading", { name: "Best candidate" });
    offline = true;
    await queryClient.invalidateQueries({ queryKey: keys.optimization("proj_1", "opt_1") });
    // The failure is reported beside the result, which a founder may be half way through reading.
    expect(await screen.findByText("Refresh unavailable.")).toBeTruthy();
    expect(best.isConnected).toBe(true);
    offline = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByText("Refresh unavailable.")).toBeNull());
    expect(best.isConnected).toBe(true);
  });

  it("clears the result when a refresh finds the optimization gone", async () => {
    let gone = false;
    fakeApi({ [ONE]: () => (gone ? failure(404, "That optimization was not found.") : json(finished())) });
    const { queryClient } = await renderScreens(optimizerScreens, HERE);
    await screen.findByRole("heading", { name: "Best candidate" });
    gone = true;
    await queryClient.invalidateQueries({ queryKey: keys.optimization("proj_1", "opt_1") });
    expect(await screen.findByText("That optimization was not found.")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Best candidate" })).toBeNull();
  });
});
