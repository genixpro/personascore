// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Improve's "Optimize content" section: the project's optimizations, how far each has got, and starting another. */
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { keys } from "@/general/frontend/backend_api/client";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { progressOf } from "./OptimizeScreen";
import { job, optimization } from "./optimizer_testing";
import { optimizerScreens } from "./screens";

const LIST = "GET /api/projects/proj_1/content-optimizations";
const HERE = "/p/proj_1/improve/optimize";

describe("OptimizeScreen", () => {
  it("offers to optimize something when nothing has been", async () => {
    fakeApi({ [LIST]: () => json([]) });
    await renderScreens(optimizerScreens, HERE);
    expect(await screen.findByText("Nothing optimized yet")).toBeTruthy();
    const start = screen
      .getAllByRole("link", { name: "Optimize content" })
      .filter((l) => l.getAttribute("href") !== HERE);
    expect(
      start.map((l) => l.getAttribute("href")),
      "one way to start, not two",
    ).toEqual([`${HERE}/new/format`]);
    const sections = within(screen.getByRole("navigation", { name: "Improve sections" }));
    expect(sections.getByRole("link", { name: "Optimize content" }).getAttribute("aria-current")).toBe("page");
    expect(sections.getByRole("link", { name: "Loops" }).getAttribute("aria-current")).toBeNull();
  });

  it("lists each optimization with its best score and where it stands, each row opening it", async () => {
    const done = optimization({
      id: "opt_2",
      name: "Pricing table",
      format_name: "Pricing",
      rounds_done: 2,
      final_check_completed: true,
      best_score: 71.6,
      job: job({ state: "done" }),
    });
    fakeApi({ [LIST]: () => json([optimization({ rounds_done: 1 }), done]) });
    const rendered = await renderScreens(optimizerScreens, HERE);
    const { user, address } = rendered;
    const rows = (await screen.findAllByRole("row")).slice(1);
    expect(rows.map((r) => r.textContent)).toEqual([
      expect.stringMatching(/^Home page heroHeroNo scoreRound 2 of 2Running/),
      expect.stringMatching(/^Pricing tablePricingScore 72Best confirmedDone/),
    ]);
    await user.click(within(rows[1]).getByText("Pricing table"));
    expect(address()).toBe(`${HERE}/opt_2`);
  });

  it("says the list could not be loaded and offers to try again", async () => {
    fakeApi({ [LIST]: () => failure(500, "The server could not complete this request.") });
    await renderScreens(optimizerScreens, HERE);
    expect(await screen.findByText("The optimizations could not be loaded")).toBeTruthy();
    expect(screen.getByRole("button", { name: /again/i })).toBeTruthy();
  });

  it("keeps the list readable through a temporary refresh failure, and recovers on retry", async () => {
    let offline = false;
    fakeApi({ [LIST]: () => (offline ? failure(503, "Refresh unavailable.") : json([optimization()])) });
    const { queryClient, user } = await renderScreens(optimizerScreens, HERE);
    const row = await screen.findByText("Home page hero");
    offline = true;
    await queryClient.invalidateQueries({ queryKey: keys.optimizations("proj_1") });
    // The failure is reported beside the list, which stays where it was.
    expect(await screen.findByText("Refresh unavailable.")).toBeTruthy();
    expect(row.isConnected).toBe(true);
    offline = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByText("Refresh unavailable.")).toBeNull());
    expect(row.isConnected).toBe(true);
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
    expect(
      progressOf({ rounds: 3, rounds_done: at.rounds_done, final_check_completed, job: job({ state: at.state }) }),
    ).toBe(words);
  });
});
