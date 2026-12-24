// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** The stepper: a small whole number with a button either side, which can also be typed. */
import { screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Stepper } from "./Stepper";

function Scores({ start = 1 }: { start?: number }) {
  const [value, setValue] = useState(start);
  return <Stepper label="Scores from Luna" value={value} min={1} max={3} onChange={setValue} />;
}

const field = () => screen.getByRole<HTMLInputElement>("textbox", { name: "Scores from Luna" });

describe("Stepper", () => {
  it("moves by one and stops at either end", async () => {
    const { user } = renderWithProviders(<Scores />);
    const less = screen.getByRole<HTMLButtonElement>("button", { name: /Decrease/ });
    const more = screen.getByRole<HTMLButtonElement>("button", { name: /Increase/ });
    expect(less.disabled, "nothing below the smallest").toBe(true);
    await user.click(more);
    await user.click(more);
    expect(field().value).toBe("3");
    expect(more.disabled, "nothing above the largest").toBe(true);
  });

  it("takes a typed number, held to the range, and keeps the last one when cleared", async () => {
    const { user } = renderWithProviders(<Scores />);
    await user.clear(field());
    await user.type(field(), "9");
    await user.tab();
    expect(field().value).toBe("3");
    await user.clear(field());
    await user.tab();
    expect(field().value, "an empty field is not a number").toBe("3");
  });
});
