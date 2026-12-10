// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { research } from "../personas_testing";
import { ResearchRecord } from "./ProfilePreview";

it("renders published age shares with confidence intervals and an exact-values table", async () => {
  const user = userEvent.setup();
  renderWithProviders(
    <ResearchRecord
      research={research({
        researched_modules: ["role", "demographics"],
        demographics: [
          {
            source_ids: ["src_1"],
            data: {
              metric: "age",
              kind: "bands",
              population: "System analysts",
              geography: "Canada",
              start_year: 2025,
              coverage: "target",
              denominator: 300,
              complete: false,
              groups: [
                {
                  label: "25–34",
                  lower_age_or_size: 25,
                  upper_age_or_size: 34,
                  value: 37,
                  interval: { kind: "confidence", level: 95, lower: 31, upper: 43 },
                },
                { label: "35–44", lower_age_or_size: 35, upper_age_or_size: 44, value: null, state: "suppressed" },
              ],
            },
          },
        ],
      })}
    />,
  );
  const card = within(screen.getByRole("region", { name: "Age distribution" }));
  expect(card.getByText("Published")).toBeTruthy();
  const chart = within(card.getByRole("list", { name: "Share of the measured population" }));
  expect(chart.getByText("95% confidence interval · 31% to 43%")).toBeTruthy();
  expect(chart.getByText("Suppressed")).toBeTruthy();
  await user.click(card.getByRole("button", { name: "Exact values" }));
  expect(within(card.getByRole("table")).getByText("37%")).toBeTruthy();
});

it("keeps legacy prose readable and identifies empty structured research", () => {
  const packet = research({
    researched_modules: ["role", "demographics"],
    claims: [
      { id: "legacy", kind: "demographic", statement: "Most hold a degree.", backing: "cited", source_ids: ["src_1"] },
    ],
  });
  const view = renderWithProviders(<ResearchRecord research={packet} />);
  expect(screen.getByText("Most hold a degree.")).toBeTruthy();
  view.rerender(<ResearchRecord research={{ ...packet, demographics: [] }} />);
  expect(screen.getByText("No usable demographic data was found.")).toBeTruthy();
  expect(screen.queryByText("Most hold a degree.")).toBeNull();
});

it("shows pay, a multi-year outlook, and the method behind modeled shares", async () => {
  const user = userEvent.setup();
  const population = {
    population: "Systems analysts",
    geography: "Canada",
    start_year: 2025,
    coverage: "target" as const,
  };
  renderWithProviders(
    <ResearchRecord
      research={research({
        researched_modules: ["role", "demographics"],
        demographics: [
          {
            source_ids: ["src_1"],
            data: {
              ...population,
              metric: "pay",
              kind: "statistic",
              value: 88000,
              unit: "currency",
              statistic: "median",
              currency: "CAD",
              pay_period: "year",
            },
          },
          {
            source_ids: ["src_1"],
            data: {
              ...population,
              metric: "employment_outlook",
              kind: "forecast",
              value: 12,
              unit: "percent_change",
              base_year: 2025,
              horizon_year: 2035,
              series: [
                { year: 2025, value: 0 },
                { year: 2035, value: 12 },
              ],
            },
          },
          {
            source_ids: ["src_1"],
            data: {
              ...population,
              metric: "gender",
              kind: "categories",
              complete: true,
              groups: [
                { label: "Women", value: 45 },
                { label: "Men", value: 53, state: "modeled", interval: { lower: 0, upper: 55, kind: "model_range" } },
                {
                  label: "Another category",
                  value: 2,
                  state: "modeled",
                  interval: { lower: 0, upper: 55, kind: "model_range" },
                },
              ],
            },
            model: {
              reference_source_ids: ["src_2"],
              reference: {
                ...population,
                population: "Technology workers",
                coverage: "broader",
                metric: "gender",
                kind: "categories",
                complete: true,
                groups: [
                  { label: "Women", value: 45 },
                  { label: "Men", value: 53 },
                  { label: "Another category", value: 2 },
                ],
              },
            },
          },
        ],
      })}
    />,
  );
  expect(
    within(screen.getByRole("region", { name: "Pay" })).getByText("CAD 88,000", { selector: "span" }),
  ).toBeTruthy();
  expect(screen.getByRole("img", { name: /published projected percentage change/i })).toBeTruthy();
  const modeled = within(screen.getByRole("region", { name: "Gender breakdown" }));
  expect(modeled.getByText("Modeled estimate")).toBeTruthy();
  await user.click(modeled.getByRole("button", { name: "How this was estimated" }));
  expect(modeled.getByText(/proportions for Technology workers/)).toBeTruthy();
});
