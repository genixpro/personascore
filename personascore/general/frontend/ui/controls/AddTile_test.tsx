// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** The dashed "add" item that leads a collection: one list item holding one link, in any layout. */
import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { AddTile } from "./AddTile";

describe("AddTile", () => {
  it.each(["grid", "list", "stack"] as const)("is a list item whose one link adds to the collection, in %s", (view) => {
    renderWithProviders(
      <ul aria-label="Scorecards">
        <AddTile view={view} href="/p/proj_1/scorecards/new">
          New scorecard
        </AddTile>
      </ul>,
    );
    const item = within(screen.getByRole("list", { name: "Scorecards" })).getByRole("listitem");
    expect(item.dataset.view, "styled for the layout it sits in").toBe(view);
    const links = within(item).getAllByRole("link");
    expect(links, "the whole item is one destination").toHaveLength(1);
    expect(links[0].getAttribute("href")).toBe("/p/proj_1/scorecards/new");
    expect(links[0].textContent, "named by its label alone; the plus is decoration").toBe("New scorecard");
  });

  it("is a button when adding happens in a dialog", async () => {
    const add = vi.fn<() => void>();
    const { user } = renderWithProviders(
      <ul>
        <AddTile view="list" onPress={add}>
          Invite a teammate
        </AddTile>
      </ul>,
    );
    expect(screen.queryByRole("link"), "there is no address to open").toBeNull();
    await user.click(screen.getByRole("button", { name: "Invite a teammate" }));
    expect(add).toHaveBeenCalledTimes(1);
  });
});
