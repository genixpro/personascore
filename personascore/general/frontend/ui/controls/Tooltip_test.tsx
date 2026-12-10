// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Button } from "./Button";
import { Hint } from "./Tooltip";

describe("Hint", () => {
  it("shows its explanation when the control gets keyboard focus", async () => {
    const { user } = renderWithProviders(
      <Hint text="Starts a pass over every changed document.">
        <Button>Re-check now</Button>
      </Hint>,
    );
    expect(screen.queryByRole("tooltip")).toBeNull();
    await user.tab();
    expect((await screen.findByRole("tooltip")).textContent).toBe("Starts a pass over every changed document.");
  });
});
