// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { PsychographicObservation } from "@/general/frontend/backend_api/types";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { claim, research } from "../personas_testing";
import { ResearchRecord } from "./ProfilePreview";

const population = { population: "Accountants and Auditors", geography: "United States", year: 2025 };

const FIGURES: PsychographicObservation[] = [
  {
    source_ids: ["src_1"],
    data: {
      ...population,
      dimension: "work_style",
      trait: "Attention to Detail",
      kind: "rating",
      value: 92,
      scale: { low: 0, high: 100 },
      coverage: "target",
    },
  },
  {
    source_ids: ["src_2"],
    data: {
      ...population,
      population: "Finance professionals",
      dimension: "attitude",
      trait: "Trust the accuracy of AI tools",
      kind: "share",
      value: 41,
      denominator: 1200,
      coverage: "broader",
    },
  },
];

it("shows psychographic findings beside published figures grouped by what they measure", () => {
  renderWithProviders(
    <ResearchRecord
      research={research({
        researched_modules: ["role", "psychographics"],
        claims: [
          claim({ id: "claim_p", kind: "psychographic", statement: "They trust a peer over any vendor." }),
          claim({
            id: "claim_g",
            kind: "psychographic",
            statement: "They fear blame most.",
            source_ids: [],
            backing: "none",
          }),
        ],
        psychographics: FIGURES,
      })}
    />,
  );
  const section = within(screen.getByRole("region", { name: /^Psychographics/ }));
  const found = within(section.getByRole("list", { name: "Psychographics found" }));
  expect(found.getByText("They trust a peer over any vendor.")).toBeTruthy();
  expect(found.queryByText("They fear blame most."), "a guess is kept apart from the findings").toBeNull();
  expect(section.getByRole("button", { name: "Unsupported guesses (1)" })).toBeTruthy();

  const styles = within(section.getByRole("region", { name: "Work styles" }));
  expect(styles.getByText("Attention to Detail")).toBeTruthy();
  expect(styles.getByText("92 on a scale of 0 to 100")).toBeTruthy();
  expect(styles.getByText("Published")).toBeTruthy();

  const attitudes = within(section.getByRole("region", { name: "Attitudes" }));
  expect(attitudes.getByText("41%")).toBeTruthy();
  expect(attitudes.getByText("Broader population")).toBeTruthy();
  expect(attitudes.getByText(/Finance professionals · United States · 2025 · n = 1,200/)).toBeTruthy();
  expect(section.queryByRole("region", { name: "Work values" }), "a dimension with no figure is left out").toBeNull();
});

it("says when nothing with a source was found", () => {
  renderWithProviders(
    <ResearchRecord
      research={research({ researched_modules: ["role", "psychographics"], claims: [], psychographics: [] })}
    />,
  );
  const section = within(screen.getByRole("region", { name: /^Psychographics/ }));
  expect(section.getByText("Nothing with a source was found.")).toBeTruthy();
});
