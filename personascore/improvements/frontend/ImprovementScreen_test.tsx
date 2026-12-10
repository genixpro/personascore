// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * One AI writes improvement's page: its progress while it works, then the best version, how it stands against the
 * founder's own version, what the scorecards said, every version, and the team's decision. The claims about which
 * is better are the careful part, so each wording is checked against the outcome the server decided.
 */
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { keys } from "@/general/frontend/backend_api/client";
import type { ImprovementDetailOut } from "@/general/frontend/backend_api/types";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { draftKey, type Draft } from "./ImprovementWizard";
import { finished, HERO_FIELDS, improvement, job, ownVersion, version } from "./improvements_testing";
import { improvementsScreens } from "./screens";

const HERE = "/p/proj_1/improve/imp_1";
const ONE = "GET /api/projects/proj_1/improvements/imp_1";

async function open(detail: ImprovementDetailOut) {
  fakeApi({ [ONE]: () => json(detail) });
  const rendered = await renderScreens(improvementsScreens, HERE);
  await screen.findByRole("heading", { level: 1, name: detail.name });
  return rendered;
}

afterEach(() => sessionStorage.clear());

describe("ImprovementScreen, AI writes", () => {
  it("shows progress and the best so far while it works, without calling it the winner", async () => {
    const working = finished({
      ...improvement({ best_version_id: "ver_1", best_score: 72 }, { rounds_done: 1 }),
      versions: [
        version({ checks: 1, low: 72, high: 72, gradings: [] }),
        version({
          id: "ver_3",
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
    expect(screen.getByRole("heading", { name: "Writing new versions" })).toBeTruthy();
    expect(screen.getByText("Round 1 of 2: judging 4 versions")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Best so far" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Improve again from this one" })).toBeNull();
    expect(screen.queryByText("judged once")).toBeNull();
    expect(screen.getByText("Not judged yet")).toBeTruthy();
    expect(screen.getAllByText("No scorecard has answered yet.").length).toBeGreaterThan(0);
  });

  it("leads with the confirmed best version, its score across two judgings and what the scorecards said", async () => {
    await open(finished());
    const best = within(screen.getByRole("heading", { name: "Best version" }).closest(".l-panel") as HTMLElement);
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
    // Every version, best first, each saying where it came from.
    const all = within(screen.getByRole("region", { name: /^Every version/ }));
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

  it.each<[ImprovementDetailOut["outcome"], RegExp]>([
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
        best_version_id: "ver_own",
        best_score: 80,
        outcome: "not_better",
        versions: [ownVersion({ score: 80, low: 78, high: 82 }), version()],
      }),
    );
    expect(screen.getByRole("heading", { name: "Your version scored highest" })).toBeTruthy();
    expect(screen.getByText("None of the new versions scored above your version.")).toBeTruthy();
    expect(screen.queryByText(/^What it tries/)).toBeNull();
  });

  it("warns that an unconfirmed best rests on one judging, and reports why a run stopped", async () => {
    const base = finished();
    const stopped = finished({
      outcome: null,
      ai: {
        ...base.ai!,
        final_check_completed: false,
        job: job({ state: "failed", error: "The model could not be reached." }),
      },
      versions: [version({ checks: 1 })],
    });
    await open(stopped);
    expect(screen.getByRole("heading", { name: "Best version, not confirmed" })).toBeTruthy();
    expect(screen.getByText(/this rests on one judging/)).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toBe(
      "The model could not be reached. Only the judging that was done was charged.",
    );
  });

  it("opens a version in full with its scorecards' notes", async () => {
    const { user } = await open(finished());
    await user.click(screen.getByRole("button", { name: "Version 2 in full, with the scorecards' notes" }));
    expect(await screen.findByText("Yesterday's sales, sorted.")).toBeTruthy();
    expect(screen.getByText((_text, el) => el?.textContent === "First impression · Score 61")).toBeTruthy();
  });

  it("copies the best version as plain text", async () => {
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

  it("starts the next AI improvement from the best: same format, goal and scorecards, with the best as the version to beat", async () => {
    const { user, address } = await open(finished());
    await user.click(screen.getByRole("button", { name: "Improve again from this one" }));
    await waitFor(() => expect(address()).toBe("/p/proj_1/improve/new/goal"));
    const draft = JSON.parse(sessionStorage.getItem(draftKey("proj_1")) ?? "{}") as Draft;
    expect(draft).toMatchObject({
      mode: "ai",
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

  it("preserves the existing improvement draft unless replacement is confirmed", async () => {
    const saved = JSON.stringify({ mode: "ai", source: "blank", name: "Unfinished pricing update" });
    sessionStorage.setItem(draftKey("proj_1"), saved);
    const { user, address } = await open(finished());
    const again = () => screen.getByRole("button", { name: "Improve again from this one" });
    await user.click(again());
    const dialog = within(screen.getByRole("alertdialog", { name: "Replace your improvement draft?" }));
    await user.click(dialog.getByRole("button", { name: "Cancel" }));
    expect(address()).toBe(HERE);
    expect(sessionStorage.getItem(draftKey("proj_1"))).toBe(saved);
    await user.click(again());
    await user.click(screen.getByRole("button", { name: "Replace draft" }));
    await waitFor(() => expect(address()).toBe("/p/proj_1/improve/new/goal"));
    expect(sessionStorage.getItem(draftKey("proj_1"))).toContain("Home page hero");
  });

  it("says an improvement could not be found and leads back to the list", async () => {
    fakeApi({ [ONE]: () => failure(404, "That improvement was not found.") });
    await renderScreens(improvementsScreens, HERE);
    expect(await screen.findByText("That improvement was not found.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "All improvements" }).getAttribute("href")).toBe("/p/proj_1/improve");
  });

  it("keeps the result readable through a temporary refresh failure, and recovers on retry", async () => {
    let offline = false;
    fakeApi({ [ONE]: () => (offline ? failure(503, "Refresh unavailable.") : json(finished())) });
    const { queryClient, user } = await renderScreens(improvementsScreens, HERE);
    const best = await screen.findByRole("heading", { name: "Best version" });
    offline = true;
    await queryClient.invalidateQueries({ queryKey: keys.improvement("proj_1", "imp_1") });
    // The failure is reported beside the result, which a founder may be half way through reading.
    expect(await screen.findByText("Refresh unavailable.")).toBeTruthy();
    expect(best.isConnected).toBe(true);
    offline = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByText("Refresh unavailable.")).toBeNull());
    expect(best.isConnected).toBe(true);
  });

  it("clears the result when a refresh finds the improvement gone", async () => {
    let gone = false;
    fakeApi({ [ONE]: () => (gone ? failure(404, "That improvement was not found.") : json(finished())) });
    const { queryClient } = await renderScreens(improvementsScreens, HERE);
    await screen.findByRole("heading", { name: "Best version" });
    gone = true;
    await queryClient.invalidateQueries({ queryKey: keys.improvement("proj_1", "imp_1") });
    expect(await screen.findByText("That improvement was not found.")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Best version" })).toBeNull();
  });

  it("records which version the team keeps, best chosen first", async () => {
    let decided = false;
    const decision = { version_id: "ver_1", note: "Ship the daily habit hero." };
    const server = fakeApi({
      [ONE]: () => json(finished(decided ? { decision } : {})),
      [`POST /api/projects/proj_1/improvements/imp_1/decision`]: () => {
        decided = true;
        return json(improvement({ decision }));
      },
    });
    const { user } = await renderScreens(improvementsScreens, HERE);
    const form = within(await screen.findByRole("region", { name: "Decision" }));
    expect(form.getByRole("button", { name: /Which version do you keep/ }).textContent).toContain(
      "Know your shop's numbers by nine",
    );
    await user.type(form.getByRole("textbox", { name: "What did you decide, and why?" }), decision.note);
    await user.click(form.getByRole("button", { name: "Save decision" }));
    expect(await screen.findByText(decision.note)).toBeTruthy();
    expect(server.sent("POST", "/api/projects/proj_1/improvements/imp_1/decision")[0]?.body).toEqual(decision);
  });
});
