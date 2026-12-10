// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { ListBox, ListBoxItem } from "./ListBox";

describe("ListBox", () => {
  it("selects one item", async () => {
    const onSelectionChange = vi.fn<(keys: "all" | Set<string | number>) => void>();
    const { user } = renderWithProviders(
      <ListBox aria-label="Personas" selectionMode="single" onSelectionChange={onSelectionChange}>
        <ListBoxItem id="a">Acme Ltd</ListBoxItem>
        <ListBoxItem id="b">Beta LLC</ListBoxItem>
      </ListBox>,
    );
    await user.click(screen.getByRole("option", { name: "Beta LLC" }));
    expect([...(onSelectionChange.mock.calls[0][0] as Set<string>)]).toEqual(["b"]);
  });
});
