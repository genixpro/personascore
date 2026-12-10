// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * Finder: choosing from more things than fit on a screen. What is chosen stays listed at the top whatever the search
 * and filters hide, the matches come a page at a time, and one or several can be chosen.
 */
import { screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Finder, type FinderItem, type FinderProps } from "./Finder";

const NAMES = [
  "Accountant",
  "Buyer",
  "Compliance officer",
  "Data scientist",
  "Engineer",
  "Facilities manager",
  "General counsel",
  "Head of Product",
  "IT manager",
  "Journalist",
  "Key account manager",
  "Logistics manager",
];
const ITEMS: FinderItem[] = NAMES.map((label, i) => ({
  value: `p${i + 1}`,
  label,
  description: i % 2 ? "Shared persona" : "Project persona",
  keywords: i === 1 ? "procurement purchasing" : undefined,
}));

const NOTHING: string[] = [];

/** The finder over local state, with the value printed, as a form uses it. */
function Pick({
  initial = NOTHING,
  ...props
}: { initial?: string[] } & Partial<Omit<FinderProps, "value" | "onChange" | "label">>) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <Finder
        label="Members"
        chosenLabel="Chosen members"
        emptyChosen="No members yet."
        searchLabel="Add members"
        selection="multiple"
        items={ITEMS}
        pageSize={5}
        {...props}
        value={value}
        onChange={setValue}
      />
      <p data-testid="value">{value.join(",")}</p>
    </>
  );
}

const value = () => screen.getByTestId("value").textContent;
const chosen = () => screen.getByRole("list", { name: "Chosen members" });
const boxes = () => screen.getAllByRole("checkbox");

describe("Finder", () => {
  it("shows the matches a page at a time, saying how many there are, and more on request", async () => {
    const { user } = renderWithProviders(<Pick />);
    expect(screen.getByRole("group", { name: "Members" }), "the whole finder is one named group").toBeTruthy();
    expect(boxes(), "only the first page is drawn").toHaveLength(5);
    expect(screen.getByRole("status").textContent).toBe("Showing 5 of 12");
    await user.click(screen.getByRole("button", { name: "Show more" }));
    expect(boxes()).toHaveLength(10);
    await user.click(screen.getByRole("button", { name: "Show more" }));
    expect(boxes(), "the last page is short").toHaveLength(12);
    expect(screen.queryByRole("button", { name: "Show more" }), "nothing more to show").toBeNull();
  });

  it("narrows the matches as the search is typed, by an item's name or its other words", async () => {
    const { user } = renderWithProviders(<Pick />);
    await user.type(screen.getByRole("searchbox", { name: "Add members" }), "manager");
    expect(screen.getByRole("status").textContent, "four names hold the word").toBe("Showing 4 of 4");
    expect(
      screen.getByRole("checkbox", { name: "Logistics manager" }),
      "one past the first page is found",
    ).toBeTruthy();
    await user.clear(screen.getByRole("searchbox", { name: "Add members" }));
    await user.type(screen.getByRole("searchbox", { name: "Add members" }), "PROCUREMENT");
    expect(screen.getByRole("checkbox", { name: "Buyer" }), "keywords match too, whatever the case").toBeTruthy();
    expect(boxes()).toHaveLength(1);
  });

  it("keeps what is chosen listed at the top while the search hides it, in the order chosen", async () => {
    const { user } = renderWithProviders(<Pick />);
    expect(within(chosen()).getByText("No members yet."), "an empty choice says so").toBeTruthy();
    await user.click(screen.getByRole("checkbox", { name: "Compliance officer" }));
    await user.click(screen.getByRole("checkbox", { name: "Accountant" }));
    expect(value(), "the value is in the order chosen").toBe("p3,p1");
    await user.type(screen.getByRole("searchbox", { name: "Add members" }), "journalist");
    expect(screen.queryByRole("checkbox", { name: "Accountant" }), "the search hides the chosen row").toBeNull();
    const names = within(chosen())
      .getAllByRole("listitem")
      .map((row) => row.querySelector(".check-label")?.textContent);
    expect(names, "but both stay in the chosen list").toEqual(["Compliance officer", "Accountant"]);
  });

  it("removes a chosen item from the chosen list or by unchecking its row", async () => {
    const { user } = renderWithProviders(<Pick initial={["p1", "p2"]} />);
    const remove = within(chosen()).getByRole("button", { name: "Remove Accountant" });
    expect(remove.textContent, "drawn as a cross, not as the word").toBe("");
    await user.click(remove);
    expect(value()).toBe("p2");
    expect(screen.getByRole<HTMLInputElement>("checkbox", { name: "Accountant" }).checked).toBe(false);
    await user.click(screen.getByRole("checkbox", { name: "Buyer" }));
    expect(value(), "unchecking the row removes it too").toBe("");
  });

  it("chooses one at a time when the selection is single", async () => {
    const { user } = renderWithProviders(<Pick selection="single" />);
    expect(screen.queryByRole("checkbox"), "single choice is a radio group, not checkboxes").toBeNull();
    await user.click(screen.getByRole("radio", { name: "Buyer" }));
    await user.click(screen.getByRole("radio", { name: "Engineer" }));
    expect(value(), "choosing another replaces the first").toBe("p5");
    expect(within(chosen()).getAllByRole("listitem")).toHaveLength(1);
    await user.click(within(chosen()).getByRole("button", { name: "Remove Engineer" }));
    expect(value(), "and the choice can be cleared").toBe("");
  });

  it("says when nothing matches and clears the search and the screen's filters together", async () => {
    const onClearFilters = vi.fn<() => void>();
    const { user } = renderWithProviders(<Pick onClearFilters={onClearFilters} />);
    const search = screen.getByRole<HTMLInputElement>("searchbox", { name: "Add members" });
    await user.type(search, "zzz");
    expect(screen.getByText("Nothing matches."), "an empty result says so").toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe("Showing 0 of 0");
    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(search.value, "the search is emptied").toBe("");
    expect(onClearFilters, "and the screen is told to reset its own filters").toHaveBeenCalledOnce();
    expect(boxes()).toHaveLength(5);
  });

  it("applies the screen's own filter and hands its controls the search's matches to count", async () => {
    const { user } = renderWithProviders(
      <Pick
        filter={(item) => item.description === "Shared persona"}
        renderFilters={(matched) => <span data-testid="count">{matched.length} found</span>}
      />,
    );
    expect(screen.getByRole("status").textContent, "half the items are shared").toBe("Showing 5 of 6");
    expect(screen.queryByRole("checkbox", { name: "Accountant" }), "a project persona is filtered out").toBeNull();
    expect(screen.getByTestId("count").textContent, "the controls count before the filter").toBe("12 found");
    await user.type(screen.getByRole("searchbox", { name: "Add members" }), "manager");
    expect(screen.getByTestId("count").textContent, "and after the search").toBe("4 found");
  });

  it("opens a row's details under it, and closes them again", async () => {
    const items = ITEMS.map((item) => (item.value === "p2" ? { ...item, details: "Signs the purchase order." } : item));
    const { user } = renderWithProviders(<Pick items={items} />);
    const toggle = screen.getByRole("button", { name: "Details of Buyer" });
    expect(toggle.textContent, "drawn as a chevron, not as the word").toBe("");
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByText("Signs the purchase order.")).toBeNull();
    await user.click(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByText("Signs the purchase order.")).toBeTruthy();
    expect(value(), "opening details chooses nothing").toBe("");
    await user.click(toggle);
    expect(screen.queryByText("Signs the purchase order.")).toBeNull();
    expect(
      screen.queryByRole("button", { name: "Details of Accountant" }),
      "a row without details has none",
    ).toBeNull();
  });

  it("lists a chosen item that can no longer be found only among the chosen, so it can be removed", async () => {
    const items = [...ITEMS, { value: "gone", label: "Withdrawn listing", unlisted: true }];
    const { user } = renderWithProviders(<Pick items={items} initial={["gone"]} />);
    await user.type(screen.getByRole("searchbox", { name: "Add members" }), "withdrawn");
    expect(screen.queryByRole("checkbox", { name: "Withdrawn listing" }), "it is not offered").toBeNull();
    await user.click(within(chosen()).getByRole("button", { name: "Remove Withdrawn listing" }));
    expect(value()).toBe("");
  });

  it("draws the screen's control beside each chosen item", () => {
    renderWithProviders(
      <Pick initial={["p1"]} renderChosenControl={(item) => <button type="button">Weight of {item.label}</button>} />,
    );
    expect(within(chosen()).getByRole("button", { name: "Weight of Accountant" })).toBeTruthy();
  });

  it("shows its error, announced and marking the group invalid, while one is given", () => {
    renderWithProviders(<Pick errorMessage="Choose at least one persona." />);
    const group = screen.getByRole("group", { name: "Members", description: "Choose at least one persona." });
    expect(group.dataset.invalid, "the group is marked invalid and described by its error").toBe("true");
    expect(screen.getByRole("alert").textContent).toBe("Choose at least one persona.");
  });
});
