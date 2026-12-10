// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Stat: the one figure a screen is about, as a labelled term and value in a card. */
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Button } from "@/general/frontend/ui/controls/Button";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Stat } from "./Stat";

describe("Stat", () => {
  it("pairs its label with its value for assistive technology", () => {
    renderWithProviders(<Stat label="Credits available" value="8" note="Your first research is free." />);
    expect(screen.getByRole("term").textContent).toBe("Credits available");
    expect(screen.getByRole("definition").textContent).toBe("8");
    expect(screen.getByText("Your first research is free.")).toBeTruthy();
  });

  it("is a plain card unless it is the view's one featured surface", () => {
    const { container, rerender } = renderWithProviders(<Stat label="Scores" value="8" />);
    expect(container.querySelector<HTMLElement>(".l-panel")?.dataset.featured).toBeUndefined();
    rerender(<Stat label="Scores" value="8" featured actions={<Button>Buy credits</Button>} />);
    expect(container.querySelector<HTMLElement>(".l-panel")?.dataset.featured).toBe("");
    expect(screen.getByRole("button", { name: "Buy credits" })).toBeTruthy();
  });
});
