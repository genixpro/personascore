// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Per-card results expose evidence from the shared capture and keep failures visible. */
import { fireEvent, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { RunResults } from "./RunResults";
import { evaluation, runCard } from "./scorecards_testing";

it("shows per-card results in the order the user selected, with the exact revision", () => {
  renderWithProviders(
    <RunResults
      project="proj_1"
      evaluationSummaries={[
        runCard({ name: "Buying readiness" }),
        runCard({
          scorecard_revision_id: "card_2",
          name: "First impression",
          score: 91,
          low: 90,
          high: 92,
          revision_number: 3,
        }),
      ]}
      evaluations={[evaluation()]}
    />,
  );
  const buttons = screen.getAllByRole("button");
  expect(buttons.map((button) => button.textContent)).toEqual([
    expect.stringMatching(/Buying readiness.*65/),
    expect.stringMatching(/First impression.*91/),
  ]);
  fireEvent.click(buttons[1]);
  expect(screen.getByRole("link", { name: "View scorecard used · revision 3" }).getAttribute("href")).toBe(
    "/p/proj_1/scorecards/card_2",
  );
});

it("shows evidence and its improvement with the matching capture page", () => {
  const open = vi.fn<(page: number, from?: string) => void>();
  renderWithProviders(
    <RunResults
      project="proj_1"
      evaluationSummaries={[runCard()]}
      evaluations={[evaluation()]}
      pdf={{
        open,
        opening: false,
        error: null,
        from: null,
      }}
    />,
  );
  const notes = screen.getAllByRole("listitem");
  expect(notes[0].textContent).toContain("The headline names product teams");
  expect(notes[0].textContent).toContain("Say what is at stake");
  fireEvent.click(within(notes[1]).getByRole("button", { name: "Open evidence PDF at page 3" }));
  expect(open).toHaveBeenCalledWith(3, expect.any(String));
});

it("lists one scorecard's criteria outright, with no row to open", () => {
  renderWithProviders(<RunResults project="proj_1" evaluationSummaries={[runCard()]} evaluations={[evaluation()]} />);
  expect(screen.queryByRole("button"), "a single scorecard is not a disclosure").toBeNull();
  expect(screen.getAllByRole("listitem")).toHaveLength(2);
});

it("shows a failed card's reason even if it has no evaluation record", () => {
  renderWithProviders(
    <RunResults
      project="proj_1"
      evaluationSummaries={[runCard({ score: null, error: "The revision is missing." })]}
      evaluations={[]}
    />,
  );
  expect(screen.getByText("The revision is missing.")).toBeTruthy();
});

it("marks only a below-50 result as a blocker on a calibrated run", () => {
  renderWithProviders(
    <RunResults
      project="proj_1"
      evaluationSummaries={[
        runCard({ name: "Below bar", score: 49.9 }),
        runCard({ scorecard_revision_id: "card_2", name: "At bar", score: 50 }),
      ]}
      evaluations={[]}
      passingScore={50}
    />,
  );
  const [below, at] = screen.getAllByRole("button");
  expect(below.textContent).toMatch(/Score 50.*Below 50/);
  expect(at.textContent).toContain("Score 50");
  expect(at.textContent).not.toContain("Below 50");
});
