/**
 * A form for content of a format: where a founder types the version they have now, so it is judged beside the
 * new versions. Each field of the format becomes the control for its kind; a field that takes several answers gets one
 * control per answer with buttons to add and remove; a group is its own fields set in.
 *
 * A text field counts its characters against its limit as they are typed. The limits are checked for real when the
 * AI improvement starts (improvements/backend/content.py), which answers with a sentence per problem.
 */
import type { FormatField } from "@/general/frontend/backend_api/types";
import { Button } from "@/general/frontend/ui/controls/Button";
import { IconButton } from "@/general/frontend/ui/controls/IconButton";
import { Checkbox, Select, TextArea, TextField } from "@/general/frontend/ui/forms/fields";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Text } from "@/general/frontend/ui/layout/Text";
import { anotherAnswer, limitsOf, repeatOf, type Content } from "./fields";
import "./improvements.css";

interface Props {
  fields: readonly FormatField[];
  value: Content;
  onChange: (value: Content) => void;
  /** The group these fields belong to and which one it is ("Plans 2"), named in each control. */
  within?: string;
}

interface ControlProps {
  field: FormatField;
  label: string;
  value: unknown;
  onChange: (value: unknown) => void;
}

/** The control for one answer to one field. */
function Control({ field, label, value, onChange }: ControlProps) {
  if (field.kind === "yes_no") {
    return (
      <Checkbox isSelected={value === true} onChange={onChange}>
        {label}
      </Checkbox>
    );
  }
  if (field.kind === "choice") {
    return (
      <Select
        label={label}
        options={(field.choices ?? []).map((c) => ({ id: c, label: c }))}
        value={typeof value === "string" ? value : null}
        onChange={(v) => onChange(String(v))}
      />
    );
  }
  if (field.kind === "group") {
    return (
      <div className="content-group" role="group" aria-label={label}>
        <Stack gap="sm">
          <Text weight="semibold">{label}</Text>
          <ContentForm
            fields={field.fields ?? []}
            value={value && typeof value === "object" ? (value as Content) : {}}
            onChange={onChange}
            within={label}
          />
        </Stack>
      </div>
    );
  }
  const text = typeof value === "string" ? value : typeof value === "number" ? String(value) : "";
  if (field.kind === "number") {
    return (
      <TextField
        label={label}
        description={limitsOf(field) || undefined}
        inputMode="decimal"
        value={text}
        onChange={onChange}
        autoComplete="off"
      />
    );
  }
  // How much of the limit is used, beside the limit itself, so a founder sees a headline run over as they type it.
  const most = field.max_length ?? null;
  // Match the server's text cleanup and count Unicode code points instead of UTF-16 units.
  const cleaned = field.long ? text.trim() : text.trim().replaceAll(/\s+/gu, " ");
  const used = most === null ? "" : ` ${Array.from(cleaned).length} of ${most} used.`;
  const description = `${limitsOf(field)}${used}`.trim() || undefined;
  const Box = field.long ? TextArea : TextField;
  return <Box label={label} description={description} value={text} onChange={onChange} autoComplete="off" />;
}

/** The format's fields as controls, in its order. */
export function ContentForm({ fields, value, onChange, within }: Props) {
  const set = (key: string, answer: unknown) => onChange({ ...value, [key]: answer });
  return (
    <Stack>
      {fields.map((f) => {
        const key = f.key ?? "";
        const held = value[key];
        const name = within ? `${within}, ${f.label}` : f.label;
        // A field that takes one answer is its control; one that takes several is a control per answer.
        const repeat = repeatOf(f);
        if (!repeat) {
          return <Control key={key} field={f} label={name} value={held} onChange={(v) => set(key, v)} />;
        }
        const answers: unknown[] = Array.isArray(held) ? held : [];
        const { at_least, at_most } = repeat;
        return (
          <Stack key={key} gap="sm">
            {answers.map((answer, i) => (
              // oxlint-disable-next-line react/no-array-index-key -- answers have no identity but their position
              <Inline key={i} align="end" wrap={false} className="content-repeat">
                <Control
                  field={f}
                  label={`${name} ${i + 1}`}
                  value={answer}
                  onChange={(v) =>
                    set(
                      key,
                      answers.map((a, j) => (j === i ? v : a)),
                    )
                  }
                />
                <IconButton
                  glyph="trash"
                  label={`Remove ${name} ${i + 1}`}
                  isDisabled={answers.length <= at_least}
                  onPress={() =>
                    set(
                      key,
                      answers.filter((_, j) => j !== i),
                    )
                  }
                />
              </Inline>
            ))}
            {answers.length < at_most && (
              <Inline>
                <Button size="sm" onPress={() => set(key, [...answers, anotherAnswer(f)])}>
                  Add another {f.label}
                </Button>
              </Inline>
            )}
          </Stack>
        );
      })}
    </Stack>
  );
}
