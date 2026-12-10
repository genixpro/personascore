// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** ItemList: the things a workspace manages (keys, members, connections), each a row with details and actions. */
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Button } from "@/general/frontend/ui/controls/Button";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Item, ItemList } from "./ItemList";

describe("ItemList", () => {
  it("is a named list inside one card", () => {
    const { container } = renderWithProviders(
      <ItemList aria-label="Workspace keys">
        <Item title="CI" />
        <Item title="Zapier" />
      </ItemList>,
    );
    const list = screen.getByRole("list", { name: "Workspace keys" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    expect(container.querySelectorAll(".l-panel")).toHaveLength(1);
    expect(list.closest(".l-panel")).not.toBeNull();
  });

  it("shows each item's title, status, details and actions in that row", () => {
    renderWithProviders(
      <ItemList aria-label="Members">
        <Item
          title="Ada"
          status={<span>Owner</span>}
          meta="ada@example.com"
          actions={<Button size="sm">Remove member</Button>}
        />
      </ItemList>,
    );
    const row = screen.getByRole("listitem");
    expect(within(row).getByText("Ada")).toBeTruthy();
    expect(within(row).getByText("Owner")).toBeTruthy();
    expect(within(row).getByText("ada@example.com")).toBeTruthy();
    expect(within(row).getByRole("button", { name: "Remove member" })).toBeTruthy();
  });
});
