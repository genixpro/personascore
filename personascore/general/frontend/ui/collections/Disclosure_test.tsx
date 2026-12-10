// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Disclosure } from "./Disclosure";

describe("Disclosure", () => {
  it("toggles its panel", async () => {
    const { user } = renderWithProviders(
      <Disclosure title="View SQL" look="link">
        <pre>select 1</pre>
      </Disclosure>,
    );
    const trigger = screen.getByRole("button", { name: "View SQL" });
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    await user.click(trigger);
    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByText("select 1")).toBeTruthy();
  });
});
