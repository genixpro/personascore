// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The progress of long-running work: the stage in the server's words, the step being worked on, a bar a screen
 * reader can read, and what a job says while it waits its turn. Also the rule for when there is progress to show.
 */
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { isActive, JobProgress, type JobProgressProps } from "./JobProgress";

/** The words a research run gives the panel; each test passes the job it is about. */
const WORDS: Omit<JobProgressProps, "job"> = {
  title: "Research in progress",
  barLabel: "Research progress",
  queuedStage: "The research is in the queue.",
  note: "You can leave this page.",
};

describe("JobProgress", () => {
  it("shows a running job's stage, the step it is on and a bar filled to the steps finished", () => {
    renderWithProviders(
      <JobProgress job={{ state: "running", stage: "Checking the sources", done: 1, total: 2 }} {...WORDS} />,
    );
    const panel = screen.getByRole("region", { name: "Research in progress" });
    expect(within(panel).getByRole("status").textContent, "the stage is said in the server's words").toBe(
      "Checking the sources",
    );
    const bar = within(panel).getByRole<HTMLProgressElement>("progressbar", { name: "Research progress" });
    expect([bar.value, bar.max], "one of two steps is finished").toEqual([1, 2]);
    expect(panel.textContent, "the step being worked on follows those finished, then the screen's note").toContain(
      "Step 2 of 2. You can leave this page.",
    );
  });

  it("never names a step past the last, when every step is finished but the job has not ended", () => {
    renderWithProviders(<JobProgress job={{ state: "running", stage: "Saving", done: 2, total: 2 }} {...WORDS} />);
    expect(screen.getByRole("region").textContent, "the last step, not a third of two").toContain("Step 2 of 2.");
  });

  it("says a queued job is waiting to start, with the screen's words in place of a stage", () => {
    renderWithProviders(<JobProgress job={{ state: "queued", stage: "", done: 0, total: 2 }} {...WORDS} />);
    const panel = screen.getByRole("region", { name: "Waiting to start" });
    expect(within(panel).getByRole("status").textContent, "what the wait is for").toBe("The research is in the queue.");
    expect(within(panel).getByRole<HTMLProgressElement>("progressbar").value, "an empty bar").toBe(0);
    expect(panel.textContent, "and how much there is to do").toContain("2 steps to go.");
  });

  it("takes its place in the page outline: a heading of level 2, or 3 inside a section", () => {
    const job = { state: "running", stage: "", done: 0, total: 2 } as const;
    const first = renderWithProviders(<JobProgress job={job} {...WORDS} />);
    expect(screen.getByRole("heading", { level: 2, name: "Research in progress" }), "on the page itself").toBeTruthy();
    first.unmount();
    renderWithProviders(<JobProgress job={job} {...WORDS} level={3} />);
    expect(screen.getByRole("heading", { level: 3, name: "Research in progress" }), "under a section").toBeTruthy();
  });

  it("draws a busy bar and names no step while the number of steps is not known", () => {
    renderWithProviders(<JobProgress job={{ state: "running", stage: "", done: 0, total: 0 }} {...WORDS} />);
    const bar = screen.getByRole<HTMLProgressElement>("progressbar");
    expect(bar.hasAttribute("value"), "no value: the browser draws it as busy, not as empty").toBe(false);
    expect(screen.getByRole("status").textContent, "a running job with no stage still says it is at work").toBe(
      "Working",
    );
    expect(screen.getByRole("region").textContent, "no step is counted").not.toContain("Step");
  });
});

describe("isActive", () => {
  it("counts a job as active until it is done or failed", () => {
    expect(
      (["queued", "running", "done", "failed"] as const).map((s) => isActive(s)),
      "queued and running are still to finish",
    ).toEqual([true, true, false, false]);
  });
});
