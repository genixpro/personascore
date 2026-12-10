// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Button } from "./Button";
import { Toolbar } from "./Toolbar";

describe("Toolbar", () => {
  it("is one tab stop, with arrow keys between its controls", async () => {
    const { user } = renderWithProviders(
      <>
        <Toolbar aria-label="Page controls">
          <Button size="sm">Previous</Button>
          <Button size="sm">Next</Button>
        </Toolbar>
        <Button>After</Button>
      </>,
    );
    expect(screen.getByRole("toolbar", { name: "Page controls" })).toBeTruthy();
    await user.tab();
    expect(document.activeElement?.textContent).toBe("Previous");
    await user.keyboard("{ArrowRight}");
    expect(document.activeElement?.textContent).toBe("Next");
    await user.tab();
    expect(document.activeElement?.textContent).toBe("After");
  });
});
