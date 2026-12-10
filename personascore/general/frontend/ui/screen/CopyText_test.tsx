// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * CopyText puts the text built at the moment of the press on the clipboard and says whether that worked, because a
 * blocked clipboard is common and a silent failure would leave the reader pasting nothing.
 */
import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { CopyText } from "./CopyText";

/** Replaces the page's clipboard with one whose writeText is the given mock, for the rest of the test. */
function clipboardWith(writeText: (text: string) => Promise<void>) {
  // user-event installs its own clipboard stub on setup, so this is defined after rendering to take its place.
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
}

describe("CopyText", () => {
  it("copies the text built when pressed and says it was copied", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue();
    let current = "before";
    const { user } = renderWithProviders(<CopyText text={() => current} />);
    clipboardWith(writeText);
    // Changed after rendering: the copy must use the text as it is at the press, not at render time.
    current = "Revenue $4.2m (CIM p. 3)";
    await user.click(screen.getByRole("button", { name: "Copy with sources" }));
    expect(writeText, "the clipboard should get the text built at the press").toHaveBeenCalledWith(current);
    expect(screen.getByRole("status").textContent, "the status line should confirm the copy").toBe("Copied.");
  });

  it("says the copy failed when the clipboard refuses", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>().mockRejectedValue(new Error("not allowed"));
    const { user } = renderWithProviders(<CopyText text={() => "x"} label="Copy" />);
    clipboardWith(writeText);
    await user.click(screen.getByRole("button", { name: "Copy" }));
    expect(screen.getByRole("status").textContent, "a refused clipboard should be reported, not ignored").toBe(
      "Could not copy. Select the text instead.",
    );
  });
});
