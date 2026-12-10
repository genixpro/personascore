// @module-tag unit
/** The field model: rows to and from the API's fields, what stops rows being used, and content in words. */
import { describe, expect, it } from "vitest";
import {
  aboutWords,
  blankContent,
  blankField,
  contentText,
  fieldsProblem,
  filledContent,
  firstWords,
  howMany,
  lengthOf,
  limitsOf,
  rowIssue,
  rulesOf,
  toEditable,
  toFields,
  withKeys,
  type EditableField,
} from "./fields";
import { HERO_FIELDS, PRICING_FIELDS } from "./improvements_testing";

const row = (change: Partial<EditableField>): EditableField => ({ ...blankField("Headline"), ...change });

describe("toFields", () => {
  it("sends each row only its own kind's settings, so a setting left from another kind is never refused", () => {
    // A row that was a number, then a choice, and is text again still remembers all three.
    const text = row({ max_length: "60", minimum: "1", maximum: "9", choices: "A\nB" });
    expect(toFields([text])).toEqual([
      {
        key: "",
        label: "Headline",
        kind: "text",
        instructions: "",
        long: false,
        min_length: null,
        max_length: 60,
        text_format: "plain",
      },
    ]);
    const choice = row({ kind: "choice", choices: " Monthly \n\nYearly\n", max_length: "60" });
    expect(toFields([choice])[0]).toEqual({
      key: "",
      label: "Headline",
      kind: "choice",
      instructions: "",
      choices: ["Monthly", "Yearly"],
    });
  });

  it("round-trips a format with a repeated group unchanged", () => {
    const again = toFields(toEditable(PRICING_FIELDS));
    expect(again[0]?.repeat).toEqual({ at_least: 2, at_most: 3 });
    expect(again[0]?.fields?.map((f) => [f.key, f.kind])).toEqual([
      ["name", "text"],
      ["price", "number"],
      ["billed", "choice"],
      ["popular", "yes_no"],
    ]);
    expect(again[0]?.fields?.[1]).toMatchObject({ minimum: 0, maximum: 999, whole: true });
  });
});

describe("withKeys", () => {
  it("gives rows the keys the server made, by position, in groups too", () => {
    // As the builder holds them before the server has seen them: no field has a key yet.
    const rows = toEditable(PRICING_FIELDS);
    for (const unkeyed of [...rows, ...rows.flatMap((r) => r.fields)]) unkeyed.key = "";
    const keyed = withKeys(rows, PRICING_FIELDS);
    expect(keyed[0]?.key).toBe("plans");
    expect(keyed[0]?.fields.map((f) => f.key)).toEqual(["name", "price", "billed", "popular"]);
  });
});

describe("fieldsProblem", () => {
  it.each<[string, EditableField[], string]>([
    ["no fields", [], "Add at least one field."],
    ["a field with no name", [row({ label: " " })], "Name every field."],
    [
      "a length that is not a whole number",
      [row({ max_length: "sixty" })],
      "Headline: give its length as a whole number of characters, up to 5000.",
    ],
    [
      "a shortest above the longest",
      [row({ min_length: "50", max_length: "10" })],
      "Headline: the longest cannot be shorter than the shortest.",
    ],
    [
      "a largest below the smallest",
      [row({ kind: "number", minimum: "5", maximum: "1" })],
      "Headline: the largest cannot be smaller than the smallest.",
    ],
    [
      "a limit that is not a number",
      [row({ kind: "number", minimum: "cheap" })],
      "Headline: the smallest and largest must be numbers.",
    ],
    [
      "one choice",
      [row({ kind: "choice", choices: "Monthly" })],
      "Headline: give at least two choices, one to a line.",
    ],
    [
      "a choice listed twice",
      [row({ kind: "choice", choices: "Monthly\nmonthly" })],
      "Headline: a choice is listed twice.",
    ],
    [
      "more answers at least than at most",
      [row({ several: true, at_least: "4", at_most: "2" })],
      "Headline: the most cannot be fewer than the fewest.",
    ],
    [
      "too many answers",
      [row({ several: true, at_least: "1", at_most: "16" })],
      "Headline: say how many, from 0 to 15.",
    ],
    ["an empty group", [row({ kind: "group" })], "Headline: add at least one field to the group."],
    ["an unnamed field in a group", [row({ kind: "group", fields: [blankField()] })], "Name every field in the group."],
  ])("says what is wrong with %s", (_, rows, problem) => {
    expect(fieldsProblem(rows)).toBe(problem);
  });

  it("passes fields that can be used, including a limit of zero and an empty limit", () => {
    expect(fieldsProblem(toEditable(HERO_FIELDS))).toBeNull();
    expect(fieldsProblem(toEditable(PRICING_FIELDS))).toBeNull();
    expect(fieldsProblem([row({ kind: "number", minimum: "0", maximum: "" })])).toBeNull();
  });
});

describe("limits in words", () => {
  it("says a field's limits as a reader would", () => {
    expect(limitsOf({ label: "H", kind: "text", max_length: 60 })).toBe("Up to 60 characters.");
    expect(limitsOf({ label: "H", kind: "text", min_length: 10, max_length: 60 })).toBe("From 10 to 60 characters.");
    expect(limitsOf({ label: "H", kind: "text", text_format: "url" })).toBe("A web address.");
    expect(limitsOf({ label: "H", kind: "text" })).toBe("");
    expect(limitsOf({ label: "P", kind: "number", minimum: 0, maximum: 999 })).toBe("From 0 to 999. A whole number.");
    expect(limitsOf({ label: "P", kind: "number", minimum: 0, whole: false })).toBe("0 or more.");
    expect(limitsOf({ label: "B", kind: "choice", choices: ["Monthly", "Yearly"] })).toBe("One of: Monthly, Yearly.");
  });

  it("says how many answers a field takes, and nothing for one", () => {
    expect(howMany({ label: "H", kind: "text" })).toBe("");
    expect(howMany({ label: "H", kind: "text", repeat: { at_least: 3, at_most: 15 } })).toBe("From 3 to 15 of these.");
    expect(howMany({ label: "H", kind: "text", repeat: { at_least: 0, at_most: 4 } })).toBe("Up to 4 of these.");
    expect(howMany({ label: "H", kind: "text", repeat: { at_least: 3, at_most: 3 } })).toBe("Exactly 3 of these.");
  });
});

describe("content", () => {
  it("starts empty with every field present and the fewest answers a repeated field may have", () => {
    expect(blankContent(HERO_FIELDS)).toEqual({ headline: "", subheadline: "" });
    expect(blankContent(PRICING_FIELDS)).toEqual({
      plans: [
        { name: "", price: "", billed: "Monthly", popular: false },
        { name: "", price: "", billed: "Monthly", popular: false },
      ],
    });
  });

  it("keeps what was typed for fields that still exist and lets go of what no longer fits", () => {
    const typed = { headline: "Know your numbers", gone: "x", subheadline: ["was a list"] };
    expect(filledContent(HERO_FIELDS, typed)).toEqual({ headline: "Know your numbers", subheadline: "" });
  });

  it("copies a lone field as its words and several fields labelled", () => {
    const text = [{ key: "text", label: "Text", kind: "text" as const }];
    expect(contentText(text, { text: "Just this." })).toBe("Just this.");
    expect(contentText(HERO_FIELDS, { headline: "Know your numbers", subheadline: "By nine." })).toBe(
      "Headline: Know your numbers\nSubheadline: By nine.",
    );
    const plans = { plans: [{ name: "Solo", price: 9, billed: "Monthly", popular: true }] };
    expect(contentText(PRICING_FIELDS, plans)).toBe(
      "Plans:\n  1. Name: Solo\n    Price: 9\n    Billed: Monthly\n    Most popular: Yes",
    );
  });

  it("names a candidate by its first words, looking into a group", () => {
    expect(firstWords(HERO_FIELDS, { headline: " Know your numbers ", subheadline: "By nine." })).toBe(
      "Know your numbers",
    );
    expect(firstWords(PRICING_FIELDS, { plans: [{ name: "Solo", price: 9 }] })).toBe("Solo");
    expect(firstWords(HERO_FIELDS, {})).toBe("");
  });
});

describe("a field in the builder's list", () => {
  it("says what stops a row being used on the row itself, and leaves a group's fields to say their own", () => {
    expect(rowIssue(row({ label: " " }))).toBe("Give this field a name.");
    expect(rowIssue(row({ kind: "choice", choices: "Monthly" }))).toBe("Give at least two choices, one to a line.");
    expect(rowIssue(row({ min_length: "80", max_length: "60" }))).toBe(
      "The longest cannot be shorter than the shortest.",
    );
    expect(rowIssue(row({ kind: "group", fields: [] }))).toBe("Add at least one field to the group.");
    // The group itself is usable; its unnamed field says so on its own row, and the step still names the problem.
    const group = row({ label: "Plans", kind: "group", fields: [blankField()] });
    expect(rowIssue(group)).toBeNull();
    expect(fieldsProblem([group])).toBe("Name every field in the group.");
    expect(rowIssue(row({ max_length: "60" }))).toBeNull();
  });

  it("puts everything a field is held to in one sentence, or says what kind of answer it is", () => {
    expect(rulesOf({ label: "Features", kind: "text", max_length: 60, repeat: { at_least: 3, at_most: 6 } })).toBe(
      "From 3 to 6 of these. Up to 60 characters.",
    );
    expect(rulesOf({ label: "Body", kind: "text" })).toBe("Any text.");
    expect(rulesOf({ label: "Seats", kind: "number", whole: false })).toBe("Any number.");
    expect(rulesOf({ label: "Popular", kind: "yes_no" })).toBe("Yes or no.");
    expect(rulesOf({ label: "Address", kind: "group", fields: [] })).toBe("A group of fields.");
  });

  it("reads a limit as a length in words when it is one, and says about how many words a number of characters is", () => {
    expect(lengthOf(row({ max_length: "60" }))?.label).toBe("A line (up to 60 characters)");
    expect(lengthOf(row({ max_length: "" }))?.label).toBe("Any length");
    expect(lengthOf(row({ max_length: "90" })), "an ad platform's own limit is a length the founder chose").toBe(
      undefined,
    );
    expect(aboutWords("140")).toBe("About 23 words.");
    expect(aboutWords("4")).toBe("About 1 word.");
    expect(aboutWords("")).toBe("");
    expect(aboutWords("lots")).toBe("");
  });
});
