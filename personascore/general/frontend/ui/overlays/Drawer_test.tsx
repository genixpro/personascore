// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { Button } from "@/general/frontend/ui/controls/Button";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Drawer } from "./Drawer";

describe("Drawer", () => {
  it("closes on Escape", async () => {
    function Menu() {
      const [open, setOpen] = useState(true);
      return (
        <>
          <p>{open ? "open" : "closed"}</p>
          <Drawer isOpen={open} onOpenChange={setOpen} aria-label="Navigation">
            <Button>All projects</Button>
          </Drawer>
        </>
      );
    }
    const { user } = renderWithProviders(<Menu />);
    const dialog = screen.getByRole("dialog", { name: "Navigation" });
    expect(within(dialog).getByRole("button", { name: "All projects" })).toBeTruthy();
    await user.keyboard("{Escape}");
    expect(screen.getByText("closed")).toBeTruthy();
  });
});
