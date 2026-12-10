// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Improve: every improvement of both kinds as one list, where each stands, and the one way to start another. */
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { keys } from "@/general/frontend/backend_api/client";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { progressOf } from "./ImproveScreen";
import { improvement, job, revised } from "./improvements_testing";
import { improvementsScreens } from "./screens";

const LIST = "GET /api/projects/proj_1/improvements";
const HERE = "/p/proj_1/improve";

describe("ImproveScreen", () => {
  it("offers to start an improvement when there is none", async () => {
    fakeApi({ [LIST]: () => json([]) });
    await renderScreens(improvementsScreens, HERE);
    expect(await screen.findByText("Nothing improved yet")).toBeTruthy();
    expect(
      screen.getAllByRole("link", { name: "Start an improvement" }).map((l) => l.getAttribute("href")),
      "one way to start, not two",
    ).toEqual([`${HERE}/new/who`]);
  });

  it("lists both kinds together, open ones first, each saying who revises it and where it stands", async () => {
    const done = improvement(
      { id: "imp_3", name: "Pricing table", best_score: 71.6, decision: { version_id: "ver_1", note: "Ship it." } },
      { format_name: "Pricing", rounds_done: 2, final_check_completed: true, job: job({ state: "done" }) },
    );
    fakeApi({
      [LIST]: () => json([improvement({}, { rounds_done: 1 }), revised({ best_score: 71, version_count: 1 }), done]),
    });
    const { user, address } = await renderScreens(improvementsScreens, HERE);
    const open = within(await screen.findByRole("list", { name: "Improvements in progress" }));
    expect(open.getAllByRole("listitem").map((r) => r.textContent)).toEqual([
      "Start an improvement",
      expect.stringMatching(/^Home page heroAI writes · Hero · First impressionNo score yetRound 2 of 2$/),
      expect.stringMatching(/^Clarify pricingYou revise · First impression54→to 711 new version · ready to decide$/),
    ]);
    const decided = within(screen.getByRole("list", { name: "Decided improvements" }));
    expect(decided.getByRole("listitem").textContent).toMatch(/Pricing table.*72Decided$/);
    await user.click(open.getByText("Clarify pricing"));
    expect(address()).toBe(`${HERE}/imp_2`);
  });

  it("says the list could not be loaded and offers to try again", async () => {
    fakeApi({ [LIST]: () => failure(500, "The server could not complete this request.") });
    await renderScreens(improvementsScreens, HERE);
    expect(await screen.findByText("The improvements could not be loaded")).toBeTruthy();
    expect(screen.getByRole("button", { name: /again/i })).toBeTruthy();
  });

  it("keeps the list readable through a temporary refresh failure, and recovers on retry", async () => {
    let offline = false;
    fakeApi({ [LIST]: () => (offline ? failure(503, "Refresh unavailable.") : json([improvement()])) });
    const { queryClient, user } = await renderScreens(improvementsScreens, HERE);
    const row = await screen.findByText("Home page hero");
    offline = true;
    await queryClient.invalidateQueries({ queryKey: keys.improvements("proj_1") });
    expect(await screen.findByText("Refresh unavailable.")).toBeTruthy();
    expect(row.isConnected).toBe(true);
    offline = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByText("Refresh unavailable.")).toBeNull());
    expect(row.isConnected).toBe(true);
  });

  it.each([
    ["/p/proj_1/improve/optimize", HERE],
    ["/p/proj_1/improve/optimize/new/format", `${HERE}/new/who`],
  ])("opens the old address %s at %s", async (old, now) => {
    fakeApi({ [LIST]: () => json([]) });
    const { address } = await renderScreens(improvementsScreens, old);
    await waitFor(() => expect(address()).toBe(now));
  });
});

describe("progressOf", () => {
  it.each([
    [{ rounds_done: 0, state: "queued" }, "Waiting to start"],
    [{ rounds_done: 0, state: "running" }, "Round 1 of 3"],
    [{ rounds_done: 3, state: "running" }, "Final check"],
    [{ rounds_done: 3, state: "done", final_check_completed: true }, "Best confirmed"],
    [{ rounds_done: 3, state: "done", final_check_completed: false }, "Finished"],
    [{ rounds_done: 2, state: "failed" }, "Stopped after round 2"],
    [{ rounds_done: 0, state: "failed" }, "Stopped"],
  ] as const)("%o reads %s", (at, words) => {
    const final_check_completed = "final_check_completed" in at ? at.final_check_completed : false;
    const ai = {
      format_name: "Hero",
      size: "standard" as const,
      rounds: 3,
      rounds_done: at.rounds_done,
      final_check_completed,
    };
    expect(progressOf({ ...ai, job: job({ state: at.state }) })).toBe(words);
  });
});
