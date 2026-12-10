// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** A control drawn as a glyph alone: it is still named in words, for assistive technology and in its tooltip. */
import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { IconButton, IconLink } from "./IconButton";

describe("IconButton and IconLink", () => {
  it("names a glyph button by its label, shows the label on focus and acts when pressed", async () => {
    const onPress = vi.fn<() => void>();
    const { user } = renderWithProviders(<IconButton glyph="trash" label="Remove Dana" onPress={onPress} />);
    const button = screen.getByRole("button", { name: "Remove Dana" });
    expect(button.textContent, "the words are not drawn, only the glyph").toBe("");
    expect(button.querySelector("svg[aria-hidden='true']"), "the glyph is decoration").not.toBeNull();
    expect(screen.queryByRole("tooltip")).toBeNull();
    await user.tab();
    expect(screen.getByRole("tooltip").textContent, "a sighted keyboard user can read what it does").toBe(
      "Remove Dana",
    );
    await user.keyboard("{Enter}");
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it("can leave the tooltip off, for a button that is focused by script", async () => {
    const { user } = renderWithProviders(<IconButton glyph="close" label="Close source viewer" tooltip={false} />);
    await user.tab();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Close source viewer" }));
    expect(screen.queryByRole("tooltip"), "nothing opens that would take the next Escape").toBeNull();
  });

  it("names a glyph link by its label and keeps its destination", () => {
    renderWithProviders(<IconLink glyph="edit" label="Edit job title" href="/p/proj_1/personas/new/who" />);
    const link = screen.getByRole("link", { name: "Edit job title" });
    expect(link.getAttribute("href")).toBe("/p/proj_1/personas/new/who");
    expect(link.textContent).toBe("");
    expect(link.querySelector("svg[aria-hidden='true']")).not.toBeNull();
  });
});
