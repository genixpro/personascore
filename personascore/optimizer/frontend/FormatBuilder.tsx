/**
 * The format builder: the fields a piece of content is made of, shown as a list to read and edited one field at a
 * time through a short run of plain questions (docs/design/content-optimization.md, "The Fields step").
 *
 * The list is the summary: each row is a field's name and a sentence of what it is held to, so a founder who took a
 * ready-made format reads it and goes on. Edit opens one row's questions under it, in a fixed order and in fixed
 * words: its name, what goes in it, that kind's own settings, how many there are, and anything the AI should know.
 * Only what is rare waits under "More options". Moving and removing are in a menu on the row. Nothing here says
 * schema, string or array, and no visible label has a field's name spliced into it; the row's buttons carry the
 * name for a screen reader.
 */
import { useId, useState } from "react";
import type { TextFormat } from "@/general/frontend/backend_api/types";
import { IconButton } from "@/general/frontend/ui/controls/IconButton";
import { Disclosure } from "@/general/frontend/ui/collections/Disclosure";
import { Button, buttonClass } from "@/general/frontend/ui/controls/Button";
import { plural } from "@/general/frontend/ui/display/format";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import { RadioCards } from "@/general/frontend/ui/forms/RadioCards";
import { Checkbox, Select, TextArea, TextField } from "@/general/frontend/ui/forms/fields";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Rows } from "@/general/frontend/ui/layout/Panel";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { ConfirmDialog } from "@/general/frontend/ui/overlays/ConfirmDialog";
import { Menu, MenuItem } from "@/general/frontend/ui/overlays/Menu";
import {
  aboutWords,
  blankField,
  INSTRUCTIONS_MAX,
  KINDS,
  LABEL_MAX,
  lengthOf,
  LENGTHS,
  MOST_FIELDS,
  rowIssue,
  rulesOf,
  toFields,
  type EditableField,
} from "./fields";
import "./optimizer.css";

export interface FormatBuilderProps {
  rows: EditableField[];
  onChange: (rows: EditableField[]) => void;
}

const MUST_BE: readonly { id: TextFormat; label: string }[] = [
  { id: "plain", label: "Any text" },
  { id: "url", label: "A web address" },
  { id: "email", label: "An email address" },
];

/** Which one field is open for editing, across the list and every group in it, and where the keyboard goes. */
interface Editing {
  /** The row whose questions are open, by its `uid`. */
  open: string | null;
  /** The row was opened by a press, so its first question takes the keyboard; a row open on arrival does not. */
  byPress: boolean;
  /** The row just closed with Done: its Edit button takes the keyboard back. */
  closed: string | null;
  edit: (uid: string) => void;
  done: (uid: string) => void;
}

/** The fields as a list, with the one being edited open under its row. */
export function FormatBuilder({ rows, onChange }: FormatBuilderProps) {
  // A field with no name yet (a blank format's first) opens ready to fill in; a ready-made format opens as a list.
  const [state, setState] = useState(() => ({
    open: rows.find((r) => !r.label.trim())?.uid ?? null,
    byPress: false,
    closed: null as string | null,
  }));
  const editing: Editing = {
    ...state,
    edit: (uid) => setState({ open: uid, byPress: true, closed: null }),
    done: (uid) => setState({ open: null, byPress: false, closed: uid }),
  };
  const heading = useId();
  return (
    <Stack gap="xs">
      <Heading level={3} id={heading}>
        Each candidate will have
      </Heading>
      <FieldList rows={rows} onChange={onChange} editing={editing} labelledBy={heading} />
    </Stack>
  );
}

interface FieldListProps extends FormatBuilderProps {
  editing: Editing;
  /** The heading that names the top list. */
  labelledBy?: string;
  /** The group these fields belong to, named in each control so a screen reader can tell the lists apart. */
  group?: string;
}

/** A list of fields with the controls to add, move and remove them. A group's own fields are the same list, one level in. */
function FieldList({ rows, onChange, editing, labelledBy, group }: FieldListProps) {
  const [removing, setRemoving] = useState<{ row: EditableField; name: string } | null>(null);
  const update = (at: number, change: Partial<EditableField>) =>
    onChange(rows.map((r, i) => (i === at ? { ...r, ...change } : r)));
  // Swap a row with its neighbour: the order is the order candidates are written and shown in.
  const move = (at: number, by: -1 | 1) => {
    const next = [...rows];
    const [row] = next.splice(at, 1);
    if (row) next.splice(at + by, 0, row);
    onChange(next);
  };
  const drop = (uid: string) => onChange(rows.filter((r) => r.uid !== uid));
  // A new field opens at once, so adding one and naming it is a single motion.
  const add = () => {
    const field = blankField();
    onChange([...rows, field]);
    editing.edit(field.uid);
  };
  const what = group ? `field in ${group}` : "field";
  return (
    <Stack gap="sm">
      <Rows
        as="ul"
        padding="md"
        ruledTop
        className="format-fields"
        aria-labelledby={labelledBy}
        aria-label={group ? `Fields in ${group}` : undefined}
      >
        {rows.map((r, at) => {
          // Controls are named by the field's own name once it has one, so "Edit Headline" reads on its own.
          const name = r.label.trim() || (group ? `field ${at + 1} in ${group}` : `${what} ${at + 1}`);
          // Removing a field that holds something asks first; one with nothing in it yet goes at once.
          const holds = Boolean(r.label.trim()) || r.fields.some((f) => f.label.trim());
          return (
            <FieldItem
              key={r.uid}
              row={r}
              name={name}
              inGroup={Boolean(group)}
              editing={editing}
              onChange={(change) => update(at, change)}
              onMoveUp={at > 0 ? () => move(at, -1) : undefined}
              onMoveDown={at < rows.length - 1 ? () => move(at, 1) : undefined}
              // The last field stays: content is made of at least one.
              onRemove={rows.length > 1 ? () => (holds ? setRemoving({ row: r, name }) : drop(r.uid)) : undefined}
            />
          );
        })}
      </Rows>
      {rows.length < MOST_FIELDS ? (
        <Inline>
          <Button onPress={add}>{group ? `Add a field to ${group}` : "Add a field"}</Button>
        </Inline>
      ) : (
        <Text tone="muted">That is the most fields one list can hold.</Text>
      )}
      <ConfirmDialog
        isOpen={removing !== null}
        onOpenChange={(isOpen) => !isOpen && setRemoving(null)}
        title={`Remove ${removing?.name ?? "field"}?`}
        confirmLabel="Remove field"
        onConfirm={() => {
          if (removing) drop(removing.row.uid);
          setRemoving(null);
        }}
      >
        {removing?.row.kind === "group"
          ? `The group and the ${plural(removing.row.fields.length, "field")} in it will be removed.`
          : "The field and its settings will be removed."}
      </ConfirmDialog>
    </Stack>
  );
}

interface FieldItemProps {
  row: EditableField;
  name: string;
  inGroup: boolean;
  editing: Editing;
  onChange: (change: Partial<EditableField>) => void;
  /** Left out when the row cannot move that way or be removed, so the menu offers only what it can do. */
  onMoveUp?: () => void;
  onMoveDown?: () => void;
  onRemove?: () => void;
}

/** One field's row: its name, what it is held to in a sentence, and its actions; its questions open under it. */
function FieldItem({ row, name, inGroup, editing, onChange, onMoveUp, onMoveDown, onRemove }: FieldItemProps) {
  const open = editing.open === row.uid;
  const named = Boolean(row.label.trim());
  const issue = rowIssue(row);
  // Drawn from the row as it is; a limit still half typed is shown as far as it goes.
  const [field] = toFields([row]);
  return (
    <li>
      <div className="format-field-row">
        <div className="format-field-body">
          <Text weight="semibold" tone={named ? undefined : "muted"}>
            {named ? row.label.trim() : "New field"}
          </Text>
          {named && field && (
            <Text size="sm" tone="muted">
              {rulesOf(field)}
            </Text>
          )}
          {issue && <Text className="format-field-issue">{issue}</Text>}
        </div>
        <Inline gap="xs" wrap={false}>
          {!open && (
            <IconButton
              glyph="edit"
              label={`Edit ${name}`}
              // Mounted again as the row closes, so Done hands the keyboard back to where the founder came from.
              autoFocus={editing.closed === row.uid}
              onPress={() => editing.edit(row.uid)}
            />
          )}
          {(onMoveUp ?? onMoveDown ?? onRemove) && (
            <Menu
              label={`More actions for ${name}`}
              trigger={<UiGlyph name="more" />}
              triggerClassName={buttonClass("quiet", "sm", true)}
              placement="bottom end"
            >
              {onMoveUp && <MenuItem onAction={onMoveUp}>Move up</MenuItem>}
              {onMoveDown && <MenuItem onAction={onMoveDown}>Move down</MenuItem>}
              {onRemove && <MenuItem onAction={onRemove}>Remove</MenuItem>}
            </Menu>
          )}
        </Inline>
      </div>
      {open && (
        <FieldEditor
          row={row}
          name={name}
          inGroup={inGroup}
          takesFocus={editing.byPress}
          onChange={onChange}
          onDone={() => editing.done(row.uid)}
        />
      )}
      {/* Cards do not nest (docs/design/visual-system.md): a group's fields sit behind a rule under its row. */}
      {row.kind === "group" && (
        <div className="format-inner-field">
          <FieldList rows={row.fields} onChange={(fields) => onChange({ fields })} editing={editing} group={name} />
        </div>
      )}
    </li>
  );
}

interface FieldEditorProps {
  row: EditableField;
  name: string;
  inGroup: boolean;
  takesFocus: boolean;
  onChange: (change: Partial<EditableField>) => void;
  onDone: () => void;
}

/** One field's questions, in the order a founder thinks of them: its name, its kind, that kind's limits, how many. */
function FieldEditor({ row, name, inGroup, takesFocus, onChange, onDone }: FieldEditorProps) {
  // A group cannot hold another group, so the kind is not offered inside one.
  const kinds = KINDS.filter((k) => !inGroup || k.id !== "group");
  return (
    <div role="group" aria-label={`Editing ${name}`} className="format-field-editor">
      <TextField
        label="What is this field called?"
        description="Such as Headline, Price or Button label."
        value={row.label}
        onChange={(label) => onChange({ label })}
        maxLength={LABEL_MAX}
        autoComplete="off"
        autoFocus={takesFocus}
        isRequired
      />
      <RadioCards
        label="What goes in it?"
        options={kinds.map((k) => ({ value: k.id, label: k.label, description: k.hint }))}
        value={row.kind}
        onChange={(kind) =>
          onChange({
            kind: kind as EditableField["kind"],
            // A new group starts with one field of its own to fill in, listed under it.
            ...(kind === "group" && row.fields.length === 0 ? { fields: [blankField()] } : {}),
          })
        }
        isRequired
      />
      {row.kind === "text" && <TextLength row={row} onChange={onChange} />}
      {row.kind === "number" && (
        <Stack gap="sm">
          <Inline gap="md" align="start">
            <TextField
              className="format-short"
              label="Smallest it can be"
              inputMode="decimal"
              value={row.minimum}
              onChange={(minimum) => onChange({ minimum })}
              autoComplete="off"
            />
            <TextField
              className="format-short"
              label="Largest it can be"
              inputMode="decimal"
              value={row.maximum}
              onChange={(maximum) => onChange({ maximum })}
              autoComplete="off"
            />
          </Inline>
          <Text size="sm" tone="muted">
            Leave either empty for no limit.
          </Text>
          <Checkbox
            isSelected={row.whole}
            onChange={(whole) => onChange({ whole })}
            description="No decimals: 49, not 49.50."
          >
            Whole numbers only
          </Checkbox>
        </Stack>
      )}
      {row.kind === "choice" && (
        <TextArea
          label="The choices"
          description="One to a line, such as Monthly and Yearly."
          value={row.choices}
          onChange={(choices) => onChange({ choices })}
          rows={3}
          isRequired
        />
      )}
      {row.kind === "group" && (
        <Text tone="muted">
          A group holds fields that belong together, such as each plan&apos;s name and price. Its fields are listed
          under it.
        </Text>
      )}
      <RadioCards
        label="How many are there?"
        options={[
          { value: "one", label: "Just one", description: "Each candidate has one of these." },
          {
            value: "several",
            label: "More than one",
            description: "Such as three headlines, or two to four pricing plans.",
          },
        ]}
        value={row.several ? "several" : "one"}
        onChange={(many) => onChange({ several: many === "several" })}
      />
      {row.several && (
        <Inline gap="md" align="start">
          <TextField
            className="format-short"
            label="Fewest"
            inputMode="numeric"
            value={row.at_least}
            onChange={(at_least) => onChange({ at_least })}
            autoComplete="off"
          />
          <TextField
            className="format-short"
            label="Most"
            inputMode="numeric"
            value={row.at_most}
            onChange={(at_most) => onChange({ at_most })}
            autoComplete="off"
          />
        </Inline>
      )}
      <TextArea
        label="Anything the AI should know?"
        description={
          row.kind === "group"
            ? "Optional. What one of these is, in a sentence."
            : "Optional. What it must say, or must not, in a sentence."
        }
        value={row.instructions}
        onChange={(instructions) => onChange({ instructions })}
        maxLength={INSTRUCTIONS_MAX}
        rows={2}
      />
      {row.kind === "text" && (
        // Open on arrival when one of its settings is in force, so nothing set is hidden.
        <Disclosure
          title="More options"
          defaultExpanded={Boolean(row.min_length.trim()) || row.text_format !== "plain"}
        >
          <Stack className="format-more">
            <TextField
              className="format-short"
              label="Shortest it can be"
              description="In characters."
              inputMode="numeric"
              value={row.min_length}
              onChange={(min_length) => onChange({ min_length })}
              autoComplete="off"
            />
            <Select
              className="format-medium"
              label="It must be"
              options={MUST_BE.map((m) => ({ id: m.id, label: m.label }))}
              value={row.text_format}
              onChange={(text_format) => onChange({ text_format: text_format as TextFormat })}
            />
            <Checkbox
              isSelected={row.long}
              onChange={(long) => onChange({ long })}
              description="For text with line breaks, such as a paragraph or a list."
            >
              It can run over several lines
            </Checkbox>
          </Stack>
        </Disclosure>
      )}
      <Inline>
        <Button onPress={onDone}>Done</Button>
      </Inline>
    </div>
  );
}

/**
 * How long a text may be, chosen in words. Each length in words stands for a limit in characters; "A length I
 * choose" shows the box for the number, with about how many words that is, for a founder who does not count
 * characters. A limit that is none of the lengths in words (an ad platform's 90) arrives as a length I choose.
 */
function TextLength({ row, onChange }: Pick<FieldEditorProps, "row" | "onChange">) {
  // Kept apart from the limit itself, so typing 60 into the box does not flip the choice to "A line" mid-word.
  const [own, setOwn] = useState(() => lengthOf(row) === undefined);
  const inWords = own ? undefined : lengthOf(row);
  return (
    <Stack gap="sm">
      <Select
        className="format-medium"
        label="How long can it be?"
        options={[...LENGTHS.map((l) => ({ id: l.id, label: l.label })), { id: "own", label: "A length I choose" }]}
        value={inWords?.id ?? "own"}
        onChange={(id) => {
          const length = LENGTHS.find((l) => l.id === id);
          setOwn(!length);
          // A length in words also says whether the text runs over a line: a paragraph does, a headline does not.
          if (length) onChange({ max_length: length.max_length, long: length.long });
        }}
      />
      {!inWords && (
        <TextField
          className="format-short"
          label="Longest it can be"
          description={["In characters, counting spaces.", aboutWords(row.max_length)].filter(Boolean).join(" ")}
          inputMode="numeric"
          value={row.max_length}
          onChange={(max_length) => onChange({ max_length })}
          autoComplete="off"
        />
      )}
    </Stack>
  );
}
