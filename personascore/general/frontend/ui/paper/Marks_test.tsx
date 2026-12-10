// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Every mark is words first: a frame, a fill or a glyph only adds to what the words already say. */
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Grade, MarginNote, Stamp } from "./Marks";

describe("marks", () => {
  it("say what they mean in words: a grade is announced as a grade, a stamp and a note by their text", () => {
    renderWithProviders(
      <>
        <Grade letter="B+" circled />
        <Stamp tone="blocker">Blocker</Stamp>
        <MarginNote label="To improve" tone="pen" glyph="improve">
          Publish a price for small shops.
        </MarginNote>
      </>,
    );
    expect(screen.getByText("B+").textContent, "a screen reader hears the word grade first").toBe("grade B+");
    expect(screen.getByText("Blocker").dataset.tone, "the stamp carries its verdict").toBe("blocker");
    const label = screen.getByText("Publish a price for small shops.").previousElementSibling;
    expect(label?.textContent).toBe("To improve");
    expect(
      label?.querySelector("svg[aria-hidden='true']"),
      "what to change is marked by a glyph, not by colour",
    ).not.toBeNull();
  });
});
