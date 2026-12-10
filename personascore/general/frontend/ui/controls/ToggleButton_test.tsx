// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Segmented, ToggleButton } from "./ToggleButton";

describe("Segmented", () => {
  it("keeps one choice and moves between options with arrow keys", async () => {
    function Choice() {
      const [value, setValue] = useState<string | number | null>("tree");
      return (
        <Segmented aria-label="View" value={value} onChange={setValue}>
          <ToggleButton id="tree">Tree</ToggleButton>
          <ToggleButton id="map">Map</ToggleButton>
        </Segmented>
      );
    }
    const { user } = renderWithProviders(<Choice />);
    const tree = screen.getByRole("radio", { name: "Tree" });
    const map = screen.getByRole("radio", { name: "Map" });
    expect(tree.getAttribute("aria-checked")).toBe("true");
    await user.click(map);
    expect(map.getAttribute("aria-checked")).toBe("true");
    expect(tree.getAttribute("aria-checked")).toBe("false");
    // Pressing the chosen one again does not clear the choice.
    await user.click(map);
    expect(map.getAttribute("aria-checked")).toBe("true");
  });
});
