// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** The rubric card: every question numbered with its share of the card, closed until the reader opens its anchors. */
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Criterion } from "@/general/frontend/backend_api/types";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { ScorecardQuestions, weightShares } from "./ScorecardQuestions";

const criteria: Criterion[] = [
  {
    id: "price",
    question: "Is the price clear?",
    weight: 3,
    anchors: [
      { score: 0, text: "No prices." },
      { score: 50, text: "Some prices." },
      { score: 100, text: "Every price." },
    ],
  },
  { id: "tiers", question: "Are the tiers distinct?", weight: 1, anchors: [{ score: 0, text: "Vague tiers." }] },
];

describe("ScorecardQuestions", () => {
  it("shows the rubric as a card whose questions are headings read with their weight as a share", () => {
    renderWithProviders(<ScorecardQuestions criteria={criteria} />);
    const card = screen.getByRole("region", { name: "Scoring rubric" });
    expect(within(card).getByText(/2 criteria/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Is the price clear? · Weight 75%" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Are the tiers distinct? · Weight 25%" })).toBeTruthy();
  });

  it("starts with every question closed, so the card reads as a list of questions first", () => {
    renderWithProviders(<ScorecardQuestions criteria={criteria} />);
    const questions = [/Is the price clear/, /Are the tiers distinct/].map((name) =>
      screen.getByRole("button", { name }),
    );
    expect(questions.map((q) => q.getAttribute("aria-expanded"))).toEqual(["false", "false"]);
    expect(screen.queryByRole("list", { name: "Anchors for criterion 1" })).toBeNull();
  });

  it("opens a question on its anchors, low to high, each read with its points", async () => {
    const { user } = renderWithProviders(<ScorecardQuestions criteria={criteria} />);
    await user.click(screen.getByRole("button", { name: /Is the price clear/ }));
    const anchors = within(screen.getByRole("list", { name: "Anchors for criterion 1" })).getAllByRole("listitem");
    expect(anchors.map((a) => a.textContent)).toEqual([
      "0 pointsNo prices.",
      "50 pointsSome prices.",
      "100 pointsEvery price.",
    ]);
    expect(
      screen.queryByRole("list", { name: "Anchors for criterion 2" }),
      "the other question stays closed",
    ).toBeNull();
  });

  it("opens every question with Expand all, and closes them again with Collapse all", async () => {
    const { user } = renderWithProviders(<ScorecardQuestions criteria={criteria} />);
    await user.click(screen.getByRole("button", { name: "Expand all" }));
    expect(screen.getByRole("list", { name: "Anchors for criterion 1" })).toBeTruthy();
    expect(screen.getByRole("list", { name: "Anchors for criterion 2" })).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Collapse all" }));
    expect(screen.queryByRole("list", { name: "Anchors for criterion 1" })).toBeNull();
    expect(screen.queryByRole("list", { name: "Anchors for criterion 2" })).toBeNull();
  });

  it("offers Collapse all once any question is open", async () => {
    const { user } = renderWithProviders(<ScorecardQuestions criteria={criteria} />);
    await user.click(screen.getByRole("button", { name: /Are the tiers distinct/ }));
    await user.click(screen.getByRole("button", { name: "Collapse all" }));
    expect(screen.queryByRole("list", { name: "Anchors for criterion 2" })).toBeNull();
  });

  it("counts every question equally when none carries any weight, rather than dividing by zero", () => {
    const [price, tiers] = criteria;
    expect(
      weightShares([
        { ...price, weight: 0 },
        { ...tiers, weight: 0 },
      ]),
    ).toEqual([0.5, 0.5]);
  });
});
