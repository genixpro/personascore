/**
 * A format's fields as the builder edits them, and what the screens say about them in words.
 *
 * Rows hold every number as typed (a string), so a half-typed limit is not thrown away, and a row keeps the settings
 * of every kind it has been, so switching a field to Number and back loses nothing. `toFields` turns rows into what
 * the API takes, sending only the settings of each row's own kind; `fieldsProblem` says in words what still stops
 * them being used. The server checks the same rules again (store/formats.py); these exist so the founder hears it
 * as they type.
 */
import type { FieldKind, FormatField, TextFormat } from "@/general/frontend/backend_api/types";
import { plural } from "@/general/frontend/ui/display/format";

/** The bounds the API enforces (store/formats.py), repeated so the builder stops at them. */
export const MOST_FIELDS = 12;
export const MOST_REPEATS = 15;
export const MOST_CHOICES = 20;
export const MOST_CHARACTERS = 5000;
export const LABEL_MAX = 60;
export const INSTRUCTIONS_MAX = 500;

/** A candidate's content, or the founder's own version: each field's answer under the field's key. */
export type Content = Record<string, unknown>;

/** One field as it is being edited. */
export interface EditableField {
  /** The row's own id on this screen, for React and for naming controls; never sent. */
  uid: string;
  /** Where the field's content is kept. Empty for a new field: the server makes it from the label. */
  key: string;
  label: string;
  kind: FieldKind;
  instructions: string;
  // Text: whether it runs over a line, its length in characters, and whether it must be an address.
  long: boolean;
  min_length: string;
  max_length: string;
  text_format: TextFormat;
  // Number.
  minimum: string;
  maximum: string;
  whole: boolean;
  /** The choices as typed, one to a line. */
  choices: string;
  /** Whether the field takes more than one answer, and how many. */
  several: boolean;
  at_least: string;
  at_most: string;
  /** A group's own fields. */
  fields: EditableField[];
}

/** The kinds a field can be, in the words the builder shows. A group cannot hold another group. */
export const KINDS: readonly { id: FieldKind; label: string; hint: string }[] = [
  { id: "text", label: "Text", hint: "Words: a headline, a paragraph, a web address." },
  { id: "number", label: "Number", hint: "A price, a count, a percentage." },
  { id: "choice", label: "One of a list", hint: "One answer from choices you give, such as Monthly or Yearly." },
  { id: "yes_no", label: "Yes or no", hint: "On or off, such as a Most popular badge." },
  { id: "group", label: "Group of fields", hint: "Fields that belong together, such as a pricing plan." },
];

let made = 0;
/** A row id no other row on this screen has. */
function uid(): string {
  made += 1;
  return `row_${made}_${Math.random().toString(36).slice(2, 8)}`;
}

/** A new field: short text, the kind most content is made of. */
export function blankField(label = ""): EditableField {
  return {
    uid: uid(),
    key: "",
    label,
    kind: "text",
    instructions: "",
    long: false,
    min_length: "",
    max_length: "",
    text_format: "plain",
    minimum: "",
    maximum: "",
    whole: true,
    choices: "",
    several: false,
    at_least: "1",
    at_most: "3",
    fields: [],
  };
}

const typed = (n: number | null | undefined) => (n === null || n === undefined ? "" : String(n));

/** How many answers a repeated field takes, with the API's own defaults for an end left out (store/formats.py). */
export function repeatOf(field: FormatField): { at_least: number; at_most: number } | null {
  return field.repeat ? { at_least: field.repeat.at_least ?? 1, at_most: field.repeat.at_most ?? 5 } : null;
}

/** Stored fields as rows to edit. */
export function toEditable(fields: readonly FormatField[]): EditableField[] {
  return fields.map((f) => ({
    ...blankField(f.label),
    key: f.key ?? "",
    kind: f.kind,
    instructions: f.instructions ?? "",
    long: f.long ?? false,
    min_length: typed(f.min_length),
    max_length: typed(f.max_length),
    text_format: f.text_format ?? "plain",
    minimum: typed(f.minimum),
    maximum: typed(f.maximum),
    whole: f.whole ?? true,
    choices: (f.choices ?? []).join("\n"),
    several: Boolean(f.repeat),
    at_least: typed(repeatOf(f)?.at_least ?? 1),
    at_most: typed(repeatOf(f)?.at_most ?? 3),
    fields: toEditable(f.fields ?? []),
  }));
}

/** A typed number, or null for an empty box. Call only on text `numberProblem` passed. */
function numberOf(text: string): number | null {
  return text.trim() === "" ? null : Number(text);
}

/** The choices typed, one to a line, without blank lines or space around them. */
export function choicesOf(row: EditableField): string[] {
  return row.choices
    .split("\n")
    .map((c) => c.trim())
    .filter(Boolean);
}

/** Rows as the API takes them, each with only its own kind's settings. Call only when `fieldsProblem` is null. */
export function toFields(rows: readonly EditableField[]): FormatField[] {
  return rows.map((r) => {
    const field: FormatField = { key: r.key, label: r.label.trim(), kind: r.kind, instructions: r.instructions.trim() };
    if (r.several) field.repeat = { at_least: Number(r.at_least), at_most: Number(r.at_most) };
    // The API refuses a setting that belongs to another kind, so what the row remembers of other kinds stays here.
    if (r.kind === "text") {
      field.long = r.long;
      field.min_length = numberOf(r.min_length);
      field.max_length = numberOf(r.max_length);
      field.text_format = r.text_format;
    } else if (r.kind === "number") {
      // An empty box is no limit, sent as null.
      field.minimum = numberOf(r.minimum);
      field.maximum = numberOf(r.maximum);
      field.whole = r.whole;
    } else if (r.kind === "choice") field.choices = choicesOf(r);
    else if (r.kind === "group") field.fields = toFields(r.fields);
    return field;
  });
}

/** The rows with the keys the server gave their fields, matched by position, so a later rename keeps its content. */
export function withKeys(rows: readonly EditableField[], fields: readonly FormatField[]): EditableField[] {
  return rows.map((r, i) => ({
    ...r,
    key: fields[i]?.key ?? r.key,
    fields: withKeys(r.fields, fields[i]?.fields ?? []),
  }));
}

/** Whether a box holds a whole number in a range, or is empty when it may be. */
function whole(text: string, lowest: number, highest: number, optional = true): boolean {
  if (text.trim() === "") return optional;
  const n = Number(text);
  return Number.isInteger(n) && n >= lowest && n <= highest;
}

/** What is wrong with a named row's own settings, as the end of a sentence about it ("say how many…"), or null. */
function settingsProblem(r: EditableField): string | null {
  // How many, then the kind's own settings: the order the builder asks for them in.
  if (r.several) {
    if (!whole(r.at_least, 0, MOST_REPEATS, false) || !whole(r.at_most, 1, MOST_REPEATS, false)) {
      return `say how many, from 0 to ${MOST_REPEATS}.`;
    }
    if (Number(r.at_most) < Number(r.at_least)) return "the most cannot be fewer than the fewest.";
  }
  // Text: lengths are whole numbers of characters, and the shortest cannot pass the longest.
  if (r.kind === "text") {
    if (!whole(r.min_length, 0, MOST_CHARACTERS) || !whole(r.max_length, 1, MOST_CHARACTERS)) {
      return `give its length as a whole number of characters, up to ${MOST_CHARACTERS}.`;
    }
    if (r.min_length.trim() && r.max_length.trim() && Number(r.max_length) < Number(r.min_length)) {
      return "the longest cannot be shorter than the shortest.";
    }
  }
  // Number: any number will do for an end, decimals and negatives included.
  if (r.kind === "number") {
    const [low, high] = [r.minimum, r.maximum].map((t) => (t.trim() === "" ? null : Number(t)));
    if ([low, high].some((n) => n !== null && !Number.isFinite(n))) return "the smallest and largest must be numbers.";
    if (low !== null && high !== null && high !== undefined && low !== undefined && high < low) {
      return "the largest cannot be smaller than the smallest.";
    }
  }
  // Choice: at least two, each said once whatever its capitals.
  if (r.kind === "choice") {
    const choices = choicesOf(r);
    if (choices.length < 2) return "give at least two choices, one to a line.";
    if (choices.length > MOST_CHOICES) return `give at most ${MOST_CHOICES} choices.`;
    if (new Set(choices.map((c) => c.toLowerCase())).size !== choices.length) return "a choice is listed twice.";
  }
  if (r.kind === "group" && r.fields.length === 0) return "add at least one field to the group.";
  return null;
}

/**
 * What stops one row being used, as a sentence to show on the row itself, or null. It speaks of the row alone: a
 * group's own fields each say what is wrong with them on their own rows.
 */
export function rowIssue(r: EditableField): string | null {
  if (!r.label.trim()) return "Give this field a name.";
  const problem = settingsProblem(r);
  return problem && `${problem.charAt(0).toUpperCase()}${problem.slice(1)}`;
}

/** What is wrong with one row or, for a group, with the first of its fields, in words that name it, or null. */
function rowProblem(r: EditableField, inGroup: boolean): string | null {
  const name = r.label.trim();
  if (!name) return inGroup ? "Name every field in the group." : "Name every field.";
  const problem = settingsProblem(r);
  if (problem) return `${name}: ${problem}`;
  return r.kind === "group" ? (r.fields.map((f) => rowProblem(f, true)).find(Boolean) ?? null) : null;
}

/** What still stops the rows being used, in words, or null when they can be. */
export function fieldsProblem(rows: readonly EditableField[]): string | null {
  if (rows.length === 0) return "Add at least one field.";
  return rows.map((r) => rowProblem(r, false)).find(Boolean) ?? null;
}

/** How many answers a field takes, in words: "From 3 to 15 of these." Nothing for a field that takes one. */
export function howMany(field: FormatField): string {
  const repeat = repeatOf(field);
  if (!repeat) return "";
  if (repeat.at_least === repeat.at_most) return `Exactly ${repeat.at_most} of these.`;
  return repeat.at_least
    ? `From ${repeat.at_least} to ${repeat.at_most} of these.`
    : `Up to ${repeat.at_most} of these.`;
}

/**
 * One answer's limits as a sentence, or "" when it has none. The same limits the model is told and every candidate
 * is checked against (improvements/backend/content.py `limits_of` and `check_content`), in a reader's words.
 */
export function limitsOf(field: FormatField): string {
  if (field.kind === "text") {
    // Zero is no limit on a text's length, so the ends are tested for being set and above zero together.
    const [low, high] = [field.min_length, field.max_length];
    const size =
      low && high
        ? `From ${low} to ${high} characters`
        : high
          ? `Up to ${high} characters`
          : low
            ? `At least ${low} characters`
            : "";
    const form =
      field.text_format === "url" ? "A web address" : field.text_format === "email" ? "An email address" : "";
    const parts = [form, size].filter(Boolean).join(", ");
    return parts ? `${parts.charAt(0).toUpperCase()}${parts.slice(1)}.` : "";
  }
  if (field.kind === "number") {
    // Zero is a real limit for a number, so these ends are tested for being set, not for being truthy.
    const [low, high] = [field.minimum ?? null, field.maximum ?? null];
    const size =
      low !== null && high !== null
        ? `From ${low} to ${high}.`
        : low !== null
          ? `${low} or more.`
          : high !== null
            ? `${high} or less.`
            : "";
    return [size, field.whole === false ? "" : "A whole number."].filter(Boolean).join(" ");
  }
  if (field.kind === "choice") return `One of: ${(field.choices ?? []).join(", ")}.`;
  return "";
}

/**
 * Everything one field is held to, as a sentence for a list of fields: how many it takes, then its limits. A field
 * held to nothing says what kind of answer it is ("Any text.").
 */
export function rulesOf(field: FormatField): string {
  const rules = [howMany(field), limitsOf(field)].filter(Boolean).join(" ");
  if (rules) return rules;
  if (field.kind === "group") return "A group of fields.";
  return field.kind === "yes_no" ? "Yes or no." : field.kind === "number" ? "Any number." : "Any text.";
}

/**
 * The lengths a text field is offered in words, each with the limit in characters it stands for and whether text
 * that long runs over several lines. A limit that is none of these is "a length I choose" in the builder.
 */
export const LENGTHS: readonly { id: string; label: string; max_length: string; long: boolean }[] = [
  { id: "words", label: "A few words (up to 30 characters)", max_length: "30", long: false },
  { id: "line", label: "A line (up to 60 characters)", max_length: "60", long: false },
  { id: "sentence", label: "A sentence or two (up to 150 characters)", max_length: "150", long: false },
  { id: "paragraph", label: "A paragraph (up to 600 characters)", max_length: "600", long: true },
  { id: "any", label: "Any length", max_length: "", long: true },
];

/** The length in words a row's limit stands for, or undefined when the limit is the founder's own number. */
export function lengthOf(row: EditableField) {
  return LENGTHS.find((l) => l.max_length === row.max_length.trim());
}

/** About how many words fit in a number of characters, for a founder who does not count characters: "About 10 words." */
export function aboutWords(characters: string): string {
  const n = Number(characters);
  if (characters.trim() === "" || !Number.isInteger(n) || n < 1) return "";
  // English runs at about six characters a word, counting the space after it.
  const words = Math.max(1, Math.round(n / 6));
  return `About ${plural(words, "word")}.`;
}

/** An empty answer to one field, ready to be typed into. */
function blankAnswer(field: FormatField): unknown {
  if (field.kind === "yes_no") return false;
  if (field.kind === "choice") return field.choices?.[0] ?? "";
  if (field.kind === "group") return blankContent(field.fields ?? []);
  return "";
}

/** One more answer to a field that takes several. */
export function anotherAnswer(field: FormatField): unknown {
  return blankAnswer(field);
}

/** Empty content of a format: every field present, a repeated one with the fewest answers it may have. */
export function blankContent(fields: readonly FormatField[]): Content {
  const content: Content = {};
  for (const f of fields) {
    const key = f.key ?? "";
    const repeat = repeatOf(f);
    content[key] = repeat ? Array.from({ length: repeat.at_least }, () => blankAnswer(f)) : blankAnswer(f);
  }
  return content;
}

/** `content` laid over empty content of the format, so every field has something to show and to type into. */
export function filledContent(fields: readonly FormatField[], content: Content | null | undefined): Content {
  const blank = blankContent(fields);
  if (!content) return blank;
  for (const f of fields) {
    const key = f.key ?? "";
    const had = content[key];
    // An answer of the wrong shape (the field became a list, or stopped being one) is let go.
    if (had !== undefined && Array.isArray(had) === Boolean(f.repeat)) blank[key] = had;
  }
  return blank;
}

/** One answer as plain text. */
function answerText(field: FormatField, value: unknown, indent: string): string {
  if (field.kind === "group" && value && typeof value === "object") {
    return "\n" + contentText(field.fields ?? [], value as Content, indent + "  ");
  }
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return typeof value === "string" || typeof value === "number" ? String(value) : "";
}

/** Content as plain text for the clipboard: a lone field is just its words; several are labelled, one to a line. */
export function contentText(fields: readonly FormatField[], content: Content, indent = ""): string {
  const only = fields.length === 1 ? fields[0] : undefined;
  if (only && !only.repeat && only.kind !== "group" && indent === "")
    return answerText(only, content[only.key ?? ""], "");
  return fields
    .map((f) => {
      const value = content[f.key ?? ""];
      if (Array.isArray(value)) {
        const items = value.map((v, i) => `${indent}  ${i + 1}. ${answerText(f, v, indent + "  ").trimStart()}`);
        return `${indent}${f.label}:\n${items.join("\n")}`;
      }
      return `${indent}${f.label}: ${answerText(f, value, indent)}`;
    })
    .join("\n");
}

/** The first words of some content, to tell candidates apart in a list: its first text answer. */
export function firstWords(fields: readonly FormatField[], content: Content): string {
  for (const f of fields) {
    const value = content[f.key ?? ""];
    const first: unknown = Array.isArray(value) ? value[0] : value;
    if (f.kind === "group" && first && typeof first === "object") {
      const inner = firstWords(f.fields ?? [], first as Content);
      if (inner) return inner;
    } else if (typeof first === "string" && first.trim()) return first.trim();
    else if (typeof first === "number") return String(first);
  }
  return "";
}

/** "3 fields", for a format's line in a list. */
export function fieldCount(fields: readonly FormatField[]): string {
  return plural(fields.length, "field");
}
