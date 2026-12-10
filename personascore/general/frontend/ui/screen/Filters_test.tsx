// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Filters: the one row of filters a screen may place on the page, above the cards it filters. */
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Filters } from "./Filters";

describe("Filters", () => {
  it("is a named group the design audit recognises as page frame", () => {
    renderWithProviders(
      <Filters aria-label="Filter personas">
        <span>Search</span>
      </Filters>,
    );
    const group = screen.getByRole("group", { name: "Filter personas" });
    expect(group.classList.contains("l-filters")).toBe(true);
  });
});
