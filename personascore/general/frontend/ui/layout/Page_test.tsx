// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** The page frame, and its option to print the paper sheet on it alone. */
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Page } from "./Page";

describe("Page", () => {
  it("marks a page that prints its sheet alone, for the print rules in Page.css", () => {
    const { container } = renderWithProviders(<Page print="sheet">content</Page>);
    expect(container.querySelector<HTMLElement>(".page")?.dataset.print).toBe("sheet");
  });

  it("prints as it is by default", () => {
    const { container } = renderWithProviders(<Page>content</Page>);
    expect(container.querySelector<HTMLElement>(".page")?.dataset.print).toBeUndefined();
  });
});
