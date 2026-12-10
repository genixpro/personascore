// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { SidePanel } from "./SidePanel";

describe("SidePanel", () => {
  it("is a named dialog, focuses Close, and closes on Escape", async () => {
    const onClose = vi.fn<() => void>();
    const { user } = renderWithProviders(
      <SidePanel
        title="[ a.pdf · p. 2 ]"
        eyebrow="Source · Document"
        onClose={onClose}
        closeLabel="Close source viewer"
      >
        <p>Body</p>
      </SidePanel>,
    );
    expect(screen.getByRole("dialog", { name: "[ a.pdf · p. 2 ]" })).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Close source viewer" }));
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
