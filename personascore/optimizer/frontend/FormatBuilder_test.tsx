// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The format builder as a founder uses it (docs/design/content-optimization.md, "The Fields step"): the fields are a
 * list to read, one field is edited at a time through plain questions in a fixed order, each kind shows only its own
 * settings, a group holds fields but never another group, and what is missing is said on the row it is missing from.
 */
import { screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { FormatBuilder } from "./FormatBuilder";
import { blankField, toEditable, toFields, type EditableField } from "./fields";
import { HERO_FIELDS, PRICING_FIELDS } from "./optimizer_testing";

/** The builder over state of its own, with the rows it holds written out as the API would get them. */
function Harness({ start }: { start: EditableField[] }) {
  const [rows, setRows] = useState(start);
  return (
    <>
      <FormatBuilder rows={rows} onChange={setRows} />
      <div role="note" aria-label="Held">
        {JSON.stringify(toFields(rows))}
      </div>
    </>
  );
}

type User = ReturnType<typeof renderWithProviders>["user"];
const held = () => JSON.parse(screen.getByLabelText("Held").textContent ?? "[]") as Record<string, unknown>[];
const list = () => within(screen.getByRole("list", { name: "Each candidate will have" }));
const nameBox = () => screen.getByRole<HTMLInputElement>("textbox", { name: "What is this field called?" });
const edit = (user: User, name: string) => user.click(screen.getByRole("button", { name: `Edit ${name}` }));
/** Choose from a row's menu of rarer actions. */
async function act(user: User, name: string, action: string) {
  await user.click(screen.getByRole("button", { name: `More actions for ${name}` }));
  await user.click(screen.getByRole("menuitem", { name: action }));
}
async function choose(user: User, select: string, option: string) {
  await user.click(screen.getByRole("button", { name: new RegExp(select) }));
  await user.click(screen.getByRole("option", { name: option }));
}

describe("FormatBuilder", () => {
  it("shows a ready-made format as a list to read, with nothing to fill in", () => {
    renderWithProviders(<Harness start={toEditable([...HERO_FIELDS, ...PRICING_FIELDS])} />);
    expect(list().getByText("Headline")).toBeTruthy();
    expect(list().getByText("Up to 60 characters.")).toBeTruthy();
    expect(list().getByText("Up to 140 characters.")).toBeTruthy();
    // A group says how many it takes, and its own fields are rows under it.
    expect(list().getByText("From 2 to 3 of these.")).toBeTruthy();
    expect(list().getByText("One of: Monthly, Yearly.")).toBeTruthy();
    expect(screen.queryAllByRole("textbox")).toHaveLength(0);
    expect(screen.queryAllByRole("radio")).toHaveLength(0);
  });

  it("opens a blank format's one field and asks for its name, its kind and its length in words", async () => {
    const { user } = renderWithProviders(<Harness start={[blankField()]} />);
    expect(list().getByText("Give this field a name.")).toBeTruthy();
    await user.type(nameBox(), "Headline");
    expect(screen.queryByText("Give this field a name.")).toBeNull();
    // A new field is text of any length; the length is chosen in words, and sets the limit in characters.
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "Text" }).checked).toBe(true);
    await choose(user, "How long can it be", "A line (up to 60 characters)");
    await user.type(screen.getByRole("textbox", { name: "Anything the AI should know?" }), "The one promise.");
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
    expect(list().getByText("Up to 60 characters.")).toBeTruthy();
    // Done returns to the list, with the way back in under the keyboard.
    await user.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.queryAllByRole("textbox")).toHaveLength(0);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Edit Headline" }));
  });

  it("edits one field at a time", async () => {
    const { user } = renderWithProviders(<Harness start={toEditable(HERO_FIELDS)} />);
    await edit(user, "Headline");
    expect(nameBox().value).toBe("Headline");
    expect(document.activeElement, "the first question takes the keyboard").toBe(nameBox());
    await edit(user, "Subheadline");
    expect(screen.getAllByRole("textbox", { name: "What is this field called?" })).toHaveLength(1);
    expect(nameBox().value).toBe("Subheadline");
  });

  it("shows a limit that is not one of the lengths in words as a length the founder chose", async () => {
    const { user } = renderWithProviders(<Harness start={toEditable(HERO_FIELDS)} />);
    await edit(user, "Subheadline");
    const longest = screen.getByRole<HTMLInputElement>("textbox", { name: "Longest it can be" });
    expect(longest.value).toBe("140");
    expect(screen.getByText(/About 23 words\./)).toBeTruthy();
    await user.clear(longest);
    await user.type(longest, "90");
    expect(held()[1]).toMatchObject({ max_length: 90 });
    // A length in words takes the box away again, and a paragraph may run over several lines.
    await choose(user, "How long can it be", "A paragraph (up to 600 characters)");
    expect(screen.queryByRole("textbox", { name: "Longest it can be" })).toBeNull();
    expect(held()[1]).toMatchObject({ max_length: 600, long: true });
    await choose(user, "How long can it be", "Any length");
    expect(held()[1]).toMatchObject({ max_length: null });
  });

  it("shows a number's and a choice's settings in place of a text's", async () => {
    const { user } = renderWithProviders(<Harness start={[blankField("Price")]} />);
    await edit(user, "Price");
    await user.click(screen.getByRole("radio", { name: "Number" }));
    expect(screen.queryByRole("button", { name: /How long can it be/ })).toBeNull();
    await user.type(screen.getByRole("textbox", { name: "Smallest it can be" }), "0");
    await user.type(screen.getByRole("textbox", { name: "Largest it can be" }), "999");
    expect(held()[0]).toMatchObject({ kind: "number", minimum: 0, maximum: 999, whole: true });
    expect(list().getByText("From 0 to 999. A whole number.")).toBeTruthy();

    await user.click(screen.getByRole("radio", { name: "One of a list" }));
    // What stops the field being used is said on its own row.
    expect(list().getByText("Give at least two choices, one to a line.")).toBeTruthy();
    await user.type(screen.getByRole("textbox", { name: "The choices" }), "Monthly{Enter}Yearly");
    expect(held()[0]).toEqual({
      key: "",
      label: "Price",
      kind: "choice",
      instructions: "",
      choices: ["Monthly", "Yearly"],
    });
    expect(screen.queryByText("Give at least two choices, one to a line.")).toBeNull();
  });

  it("asks how many of every field, without opening More options", async () => {
    const { user } = renderWithProviders(<Harness start={toEditable(HERO_FIELDS).slice(0, 1)} />);
    await edit(user, "Headline");
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "Just one" }).checked).toBe(true);
    await user.click(screen.getByRole("radio", { name: "More than one" }));
    await user.clear(screen.getByRole("textbox", { name: "Most" }));
    await user.type(screen.getByRole("textbox", { name: "Most" }), "5");
    expect(held()[0]).toMatchObject({ repeat: { at_least: 1, at_most: 5 }, max_length: 60 });
    expect(list().getByText("From 1 to 5 of these. Up to 60 characters.")).toBeTruthy();
  });

  it("keeps the rare settings under More options, and opens it when one of them is set", async () => {
    const address = { key: "link", label: "Link", kind: "text" as const, text_format: "url" as const };
    const { user } = renderWithProviders(<Harness start={toEditable([...HERO_FIELDS.slice(0, 1), address])} />);
    await edit(user, "Headline");
    expect(screen.queryByRole("textbox", { name: "Shortest it can be" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "More options" }));
    await user.type(screen.getByRole("textbox", { name: "Shortest it can be" }), "10");
    expect(held()[0]).toMatchObject({ min_length: 10, max_length: 60 });
    expect(list().getByText("From 10 to 60 characters.")).toBeTruthy();
    // A setting in force is never hidden: a web address opens with More options already open.
    await edit(user, "Link");
    expect(screen.getByRole("button", { name: /It must be/ }).textContent).toContain("A web address");
  });

  it("lets a group hold fields but not another group", async () => {
    const { user } = renderWithProviders(<Harness start={[blankField("Plans")]} />);
    await edit(user, "Plans");
    await user.click(screen.getByRole("radio", { name: "Group of fields" }));
    // A group starts with one field of its own to fill in, listed under it.
    expect(held()[0]).toMatchObject({ kind: "group", fields: [{ label: "", kind: "text" }] });
    await edit(user, "field 1 in Plans");
    const kinds = within(screen.getByRole("radiogroup", { name: "What goes in it?" }));
    for (const kind of ["Text", "Number", "One of a list", "Yes or no"]) {
      expect(kinds.getByRole("radio", { name: kind })).toBeTruthy();
    }
    expect(kinds.getAllByRole("radio"), "a group is not offered inside a group").toHaveLength(4);
    await user.type(nameBox(), "Plan name");
    await user.click(screen.getByRole("radio", { name: "Yes or no" }));
    expect(held()[0]).toMatchObject({ kind: "group", fields: [{ label: "Plan name", kind: "yes_no" }] });
    await user.click(screen.getByRole("button", { name: "Add a field to Plans" }));
    expect(nameBox().value, "the new field opens to be named").toBe("");
    await user.type(nameBox(), "Price");
    expect(held()[0]).toMatchObject({ fields: [{ label: "Plan name" }, { label: "Price" }] });
  });

  it("adds, moves and removes fields from each row's menu, asks before removing a named one, and keeps the last", async () => {
    const { user } = renderWithProviders(<Harness start={toEditable(HERO_FIELDS)} />);
    const labels = () => held().map((f) => f.label);
    await act(user, "Subheadline", "Move up");
    expect(labels()).toEqual(["Subheadline", "Headline"]);
    await user.click(screen.getByRole("button", { name: "Add a field" }));
    expect(labels()).toEqual(["Subheadline", "Headline", ""]);
    expect(nameBox().value, "the new field opens to be named").toBe("");
    // A field with nothing in it goes at once; a named one asks first.
    await act(user, "field 3", "Remove");
    expect(labels()).toEqual(["Subheadline", "Headline"]);
    await act(user, "Headline", "Remove");
    expect(labels(), "nothing is removed until the founder confirms").toEqual(["Subheadline", "Headline"]);
    await user.click(
      within(screen.getByRole("alertdialog", { name: "Remove Headline?" })).getByRole("button", {
        name: "Remove field",
      }),
    );
    expect(labels()).toEqual(["Subheadline"]);
    expect(
      screen.queryByRole("button", { name: "More actions for Subheadline" }),
      "the last field cannot be moved or removed, so it has no menu",
    ).toBeNull();
  });

  it("never splices a field's name into a visible label, and never shows a developer's word", async () => {
    const { user } = renderWithProviders(<Harness start={toEditable([...HERO_FIELDS, ...PRICING_FIELDS])} />);
    await edit(user, "Headline");
    await user.click(screen.getByRole("button", { name: "More options" }));
    const labels = [...document.querySelectorAll("label, .field-label")].map((l) => l.textContent ?? "");
    expect(labels.length).toBeGreaterThan(5);
    expect(labels.filter((l) => l.includes("Headline"))).toEqual([]);
    expect(document.body.textContent).not.toMatch(/schema|json|string|array|object|boolean|integer/i);
  });
});
