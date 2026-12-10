/**
 * The format builder: the fields a piece of content is made of, edited as a short list of plain questions.
 *
 * It follows what form and survey builders for non-technical people do (docs/design/content-optimization.md, "What we
 * borrowed"): the name comes first and the kind second; a new field is short text, the commonest kind; the one limit
 * most content has, its longest length, is in view, and the rest wait under "More options"; choices are typed one to
 * a line; "more than one" is a switch on any field, not a kind of its own; and a preview beside the list shows what a
 * candidate will consist of as it is built. Nothing here says schema, string or array.
 */
import type { TextFormat } from "@/general/frontend/backend_api/types";
import { Disclosure } from "@/general/frontend/ui/collections/Disclosure";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Checkbox, Select, TextArea, TextField } from "@/general/frontend/ui/forms/fields";
import { Columns, Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { FormatOutline } from "./FormatOutline";
import {
  blankField,
  fieldsProblem,
  INSTRUCTIONS_MAX,
  KINDS,
  LABEL_MAX,
  MOST_FIELDS,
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

/** The fields on the left and what a candidate will consist of on the right; one under the other on a phone. */
export function FormatBuilder({ rows, onChange }: FormatBuilderProps) {
  const problem = fieldsProblem(rows);
  return (
    <Columns layout="2:1">
      <Stack>
        <FieldList rows={rows} onChange={onChange} />
        {problem && <Text role="status">{problem}</Text>}
      </Stack>
      <Panel padding="md" className="format-preview">
        <Stack gap="sm">
          <Heading level={3}>Each candidate will have</Heading>
          {/* Drawn from the rows as they are; a row still missing something is shown as far as it goes. */}
          <FormatOutline fields={toFields(rows.filter((r) => r.label.trim()))} />
        </Stack>
      </Panel>
    </Columns>
  );
}

interface FieldListProps extends FormatBuilderProps {
  /** The group these fields belong to, named in each control so a screen reader can tell the lists apart. */
  group?: string;
}

/** A list of fields with controls to add, move and remove them. A group's own fields are the same list, one level in. */
function FieldList({ rows, onChange, group }: FieldListProps) {
  const update = (at: number, change: Partial<EditableField>) =>
    onChange(rows.map((r, i) => (i === at ? { ...r, ...change } : r)));
  // Swap a row with its neighbour: the order is the order candidates are written and shown in.
  const move = (at: number, by: -1 | 1) => {
    const next = [...rows];
    const [row] = next.splice(at, 1);
    if (row) next.splice(at + by, 0, row);
    onChange(next);
  };
  const what = group ? `field in ${group}` : "field";
  return (
    <Stack>
      {rows.map((r, at) => {
        // Controls are named by the field's own name once it has one, so "Remove Headline" reads on its own.
        const name = r.label.trim() || `${what} ${at + 1}`;
        const row = (
          <Stack>
            <FieldRow row={r} name={name} inGroup={Boolean(group)} onChange={(change) => update(at, change)} />
            <Inline>
              <Button size="sm" isDisabled={at === 0} onPress={() => move(at, -1)} aria-label={`Move ${name} up`}>
                Move up
              </Button>
              <Button
                size="sm"
                isDisabled={at === rows.length - 1}
                onPress={() => move(at, 1)}
                aria-label={`Move ${name} down`}
              >
                Move down
              </Button>
              <Button
                size="sm"
                isDisabled={rows.length === 1}
                onPress={() => onChange(rows.filter((_, i) => i !== at))}
                aria-label={`Remove ${name}`}
              >
                Remove
              </Button>
            </Inline>
          </Stack>
        );
        // Cards do not nest (docs/design/visual-system.md): a group's fields sit behind a rule inside its card.
        return group ? (
          <div key={r.uid} className="format-inner-field">
            {row}
          </div>
        ) : (
          <Panel key={r.uid}>{row}</Panel>
        );
      })}
      {rows.length < MOST_FIELDS ? (
        <Inline>
          <Button onPress={() => onChange([...rows, blankField()])}>
            {group ? `Add a field to ${group}` : "Add a field"}
          </Button>
        </Inline>
      ) : (
        <Text tone="muted">That is the most fields one list can hold.</Text>
      )}
    </Stack>
  );
}

interface FieldRowProps {
  row: EditableField;
  name: string;
  inGroup: boolean;
  onChange: (change: Partial<EditableField>) => void;
}

/** One field: its name, its kind, the settings of that kind, and what the AI should write in it. */
function FieldRow({ row, name, inGroup, onChange }: FieldRowProps) {
  // A group cannot hold another group, so the kind is not offered inside one.
  const kinds = KINDS.filter((k) => !inGroup || k.id !== "group");
  return (
    <Stack>
      <Columns layout="2:1" gap="md" collapse="sm">
        <TextField
          label="Field name"
          value={row.label}
          onChange={(label) => onChange({ label })}
          placeholder="Headline"
          maxLength={LABEL_MAX}
          autoComplete="off"
          isRequired
        />
        <Select
          label={`Kind of ${name}`}
          options={kinds.map((k) => ({ id: k.id, label: k.label }))}
          value={row.kind}
          onChange={(kind) => onChange({ kind: kind as EditableField["kind"] })}
          description={KINDS.find((k) => k.id === row.kind)?.hint}
        />
      </Columns>
      {row.kind === "text" && (
        <Inline gap="md" align="end">
          <TextField
            label={`Longest ${name} can be`}
            description="In characters. Leave empty for no limit."
            inputMode="numeric"
            value={row.max_length}
            onChange={(max_length) => onChange({ max_length })}
            autoComplete="off"
          />
          <Checkbox isSelected={row.long} onChange={(long) => onChange({ long })}>
            More than one line
          </Checkbox>
        </Inline>
      )}
      {row.kind === "number" && (
        <Inline gap="md" align="end">
          <TextField
            label={`Smallest ${name} can be`}
            inputMode="decimal"
            value={row.minimum}
            onChange={(minimum) => onChange({ minimum })}
            autoComplete="off"
          />
          <TextField
            label={`Largest ${name} can be`}
            inputMode="decimal"
            value={row.maximum}
            onChange={(maximum) => onChange({ maximum })}
            autoComplete="off"
          />
        </Inline>
      )}
      {row.kind === "choice" && (
        <TextArea
          label={`Choices for ${name}`}
          description="One to a line."
          value={row.choices}
          onChange={(choices) => onChange({ choices })}
          rows={3}
          isRequired
        />
      )}
      {row.kind === "group" && (
        <Stack gap="sm">
          <Text tone="muted">The fields that belong together in {name}:</Text>
          <FieldList rows={row.fields} onChange={(fields) => onChange({ fields })} group={name} />
        </Stack>
      )}
      {row.kind !== "group" && (
        <TextArea
          label={`Instructions for the AI about ${name}`}
          description="Optional. What belongs here, in a sentence: what it must say, or must not."
          value={row.instructions}
          onChange={(instructions) => onChange({ instructions })}
          maxLength={INSTRUCTIONS_MAX}
          rows={2}
        />
      )}
      <Disclosure title={`More options for ${name}`} look="link">
        <Stack>
          <Checkbox
            isSelected={row.several}
            onChange={(several) => onChange({ several })}
            description="Such as three headlines, or one to four pricing plans."
          >
            Allow more than one
          </Checkbox>
          {row.several && (
            <Inline gap="md" align="end">
              <TextField
                label={`Fewest of ${name}`}
                inputMode="numeric"
                value={row.at_least}
                onChange={(at_least) => onChange({ at_least })}
                autoComplete="off"
              />
              <TextField
                label={`Most of ${name}`}
                inputMode="numeric"
                value={row.at_most}
                onChange={(at_most) => onChange({ at_most })}
                autoComplete="off"
              />
            </Inline>
          )}
          {row.kind === "text" && (
            <Inline gap="md" align="end">
              <TextField
                label={`Shortest ${name} can be`}
                description="In characters."
                inputMode="numeric"
                value={row.min_length}
                onChange={(min_length) => onChange({ min_length })}
                autoComplete="off"
              />
              <Select
                label={`${name} must be`}
                options={MUST_BE.map((m) => ({ id: m.id, label: m.label }))}
                value={row.text_format}
                onChange={(text_format) => onChange({ text_format: text_format as TextFormat })}
              />
            </Inline>
          )}
          {row.kind === "number" && (
            <Checkbox isSelected={row.whole} onChange={(whole) => onChange({ whole })}>
              Whole numbers only
            </Checkbox>
          )}
          {row.kind === "group" && (
            <TextArea
              label={`Instructions for the AI about ${name}`}
              description="Optional. What one of these is, in a sentence."
              value={row.instructions}
              onChange={(instructions) => onChange({ instructions })}
              maxLength={INSTRUCTIONS_MAX}
              rows={2}
            />
          )}
        </Stack>
      </Disclosure>
    </Stack>
  );
}
