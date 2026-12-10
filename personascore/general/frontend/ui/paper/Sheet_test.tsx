// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** The sheet follows the page's theme and lays out a result's header; a form's particulars can be for paper only. */
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Sheet, SheetBox, SheetHeader } from "./Sheet";

describe("Sheet", () => {
  it("follows the page's theme rather than forcing one, and heads the form with its title and headline box", () => {
    renderWithProviders(
      <Sheet aria-label="Review scorecard">
        <SheetHeader title="Review scorecard" meta="acme.example" aside={<SheetBox label="Panel score">74</SheetBox>} />
      </Sheet>,
    );
    const sheet = screen.getByRole("article", { name: "Review scorecard" });
    expect(sheet.dataset.psTheme, "no theme of its own: the kit on it keeps the page's theme").toBeUndefined();
    expect(screen.getByRole("heading", { name: "Review scorecard" }), "the title is a heading").toBeTruthy();
    expect(screen.getByText("Panel score").parentElement?.textContent, "the box shows its caption and value").toBe(
      "Panel score74",
    );
  });
});
