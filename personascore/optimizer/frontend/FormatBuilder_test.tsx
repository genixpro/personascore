// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The format builder as a founder uses it: fields are named first and given a kind second, each kind shows only its
 * own settings, a group holds fields but never another group, and the preview follows what is typed.
 */
import { screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { FormatBuilder } from "./FormatBuilder";
import { blankField, toEditable, toFields, type EditableField } from "./fields";
import { HERO_FIELDS } from "./optimizer_testing";

/** The builder over state of its own, with the rows it holds written out as the API would get them. */
function Harness({ start }: { start: EditableField[] }) {
  const [rows, setRows] = useState(start);
  return (
    <>
      <FormatBuilder rows={rows} onChange={setRows} />
      <div role="note" aria-label="Fields">
        {JSON.stringify(toFields(rows))}
      </div>
    </>
  );
}

const held = () => JSON.parse(screen.getByLabelText("Fields").textContent ?? "[]") as Record<string, unknown>[];
const preview = () =>
  within(screen.getByRole("heading", { name: "Each candidate will have" }).parentElement as HTMLElement);

describe("FormatBuilder", () => {
  it("builds a field from its name, then its kind, then that kind's own settings", async () => {
    const { user } = renderWithProviders(<Harness start={[blankField()]} />);
    expect(screen.getByRole("status").textContent).toBe("Name every field.");
    await user.type(screen.getByRole("textbox", { name: "Field name" }), "Headline");
    // A new field is short text, and the one limit most content has is in view without opening anything.
    await user.type(screen.getByRole("textbox", { name: "Longest Headline can be" }), "60");
    await user.type(
      screen.getByRole("textbox", { name: "Instructions for the AI about Headline" }),
      "The one promise.",
    );
    expect(held()).toEqual([
      {
        key: "",
        label: "Headline",
        kind: "text",
        instructions: "The one promise.",
        long: false,
        min_length: null,
        max_length: 60,
        text_format: "plain",
      },
    ]);
    expect(screen.queryByRole("status")).toBeNull();
    expect(preview().getByText("Headline")).toBeTruthy();
    expect(preview().getByText("Up to 60 characters.")).toBeTruthy();
  });

  it("shows a number's and a choice's settings in place of a text's", async () => {
    const { user } = renderWithProviders(<Harness start={[blankField("Price")]} />);
    await user.click(screen.getByRole("button", { name: /Kind of Price/ }));
    await user.click(screen.getByRole("option", { name: "Number" }));
    expect(screen.queryByRole("textbox", { name: "Longest Price can be" })).toBeNull();
    await user.type(screen.getByRole("textbox", { name: "Smallest Price can be" }), "0");
    await user.type(screen.getByRole("textbox", { name: "Largest Price can be" }), "999");
    expect(held()[0]).toMatchObject({ kind: "number", minimum: 0, maximum: 999, whole: true });
    expect(preview().getByText("From 0 to 999. A whole number.")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: /Kind of Price/ }));
    await user.click(screen.getByRole("option", { name: "One of a list" }));
    expect(screen.getByRole("status").textContent).toBe("Price: give at least two choices, one to a line.");
    await user.type(screen.getByRole("textbox", { name: "Choices for Price" }), "Monthly{Enter}Yearly");
    expect(held()[0]).toEqual({
      key: "",
      label: "Price",
      kind: "choice",
      instructions: "",
      choices: ["Monthly", "Yearly"],
    });
  });

  it("keeps rarer settings under More options: more than one, a shortest length, what the text must be", async () => {
    const { user } = renderWithProviders(<Harness start={toEditable(HERO_FIELDS).slice(0, 1)} />);
    expect(screen.queryByRole("checkbox", { name: "Allow more than one" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "More options for Headline" }));
    await user.click(screen.getByRole("checkbox", { name: "Allow more than one" }));
    await user.clear(screen.getByRole("textbox", { name: "Most of Headline" }));
    await user.type(screen.getByRole("textbox", { name: "Most of Headline" }), "5");
    await user.type(screen.getByRole("textbox", { name: "Shortest Headline can be" }), "10");
    expect(held()[0]).toMatchObject({ repeat: { at_least: 1, at_most: 5 }, min_length: 10, max_length: 60 });
    expect(preview().getByText("From 1 to 5 of these. From 10 to 60 characters.")).toBeTruthy();
  });

  it("lets a group hold fields but not another group", async () => {
    const { user } = renderWithProviders(<Harness start={[blankField("Plans")]} />);
    await user.click(screen.getByRole("button", { name: /Kind of Plans/ }));
    await user.click(screen.getByRole("option", { name: "Group of fields" }));
    expect(screen.getByRole("status").textContent).toBe("Plans: add at least one field to the group.");
    await user.click(screen.getByRole("button", { name: "Add a field to Plans" }));
    const names = screen.getAllByRole("textbox", { name: "Field name" });
    await user.type(names[1], "Plan name");
    await user.click(screen.getByRole("button", { name: /Kind of Plan name/ }));
    const offered = screen.getAllByRole("option").map((o) => o.textContent);
    expect(offered, "a group is not offered inside a group").toEqual(["Text", "Number", "One of a list", "Yes or no"]);
    await user.click(screen.getByRole("option", { name: "Yes or no" }));
    expect(held()[0]).toMatchObject({ kind: "group", fields: [{ label: "Plan name", kind: "yes_no" }] });
  });

  it("adds, reorders and removes fields, and never removes the last", async () => {
    const { user } = renderWithProviders(<Harness start={toEditable(HERO_FIELDS)} />);
    const labels = () => held().map((f) => f.label);
    await user.click(screen.getByRole("button", { name: "Move Subheadline up" }));
    expect(labels()).toEqual(["Subheadline", "Headline"]);
    await user.click(screen.getByRole("button", { name: "Add a field" }));
    expect(labels()).toEqual(["Subheadline", "Headline", ""]);
    await user.click(screen.getByRole("button", { name: "Remove field 3" }));
    await user.click(screen.getByRole("button", { name: "Remove Headline" }));
    expect(labels()).toEqual(["Subheadline"]);
    expect(screen.getByRole("button", { name: "Remove Subheadline" }).hasAttribute("disabled")).toBe(true);
  });

  it("never shows a developer's word for anything", () => {
    renderWithProviders(<Harness start={toEditable(HERO_FIELDS)} />);
    expect(document.body.textContent).not.toMatch(/schema|json|string|array|object|boolean|integer/i);
  });
});
