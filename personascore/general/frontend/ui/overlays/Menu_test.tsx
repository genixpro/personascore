// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The kit's Menu: a button that opens a list of actions and links. It opens on press, a link item navigates, an
 * action item runs and closes the menu, and a section's heading names its group to assistive technology.
 */
import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Menu, MenuItem, MenuSection, MenuSeparator } from "./Menu";

/** A menu with one link, one action and one titled section, as the sidebar uses it. */
function renderMenu(onAction = vi.fn<() => void>()) {
  const result = renderWithProviders(
    <Menu label="Switch project" trigger="Acme">
      <MenuSection title="Projects">
        <MenuItem href="/p/proj_2">Globex</MenuItem>
      </MenuSection>
      <MenuSeparator />
      <MenuItem onAction={onAction}>Sign out</MenuItem>
    </Menu>,
  );
  return { ...result, onAction };
}

describe("Menu", () => {
  it("is a button named by its label that shows its trigger content, and opens a menu on press", async () => {
    const { user } = renderMenu();
    const button = screen.getByRole("button", { name: "Switch project" });
    expect(button.textContent, "the trigger shows what it was given").toContain("Acme");
    expect(screen.queryByRole("menu"), "closed until pressed").toBeNull();
    await user.click(button);
    expect(screen.getByRole("menu"), "pressing opens the menu").toBeTruthy();
  });

  it("draws a link item as a link to its address, inside a group named by the section's title", async () => {
    const { user } = renderMenu();
    await user.click(screen.getByRole("button", { name: "Switch project" }));
    const group = screen.getByRole("group", { name: "Projects" });
    expect(
      within(group).getByRole("menuitem", { name: "Globex" }).getAttribute("href"),
      "the item carries its address",
    ).toBe("/p/proj_2");
  });

  it("runs an action item and closes the menu", async () => {
    const { user, onAction } = renderMenu();
    await user.click(screen.getByRole("button", { name: "Switch project" }));
    await user.click(screen.getByRole("menuitem", { name: "Sign out" }));
    expect(onAction, "the item's action ran once").toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu"), "and the menu closed").toBeNull();
  });
});
