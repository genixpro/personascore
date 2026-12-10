/**
 * A piece of content laid out by its format, read-only: a written version, or the founder's own version. Each answer sits
 * under its field's name; a field with several answers is a numbered list; a group is its fields set in.
 */
import type { FormatField } from "@/general/frontend/backend_api/types";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Text } from "@/general/frontend/ui/layout/Text";
import type { Content } from "./fields";
import "./improvements.css";

interface Props {
  fields: readonly FormatField[];
  content: Content;
  /** Draw the first field's answer large: for the one version a view leads with. */
  lead?: boolean;
}

/** One answer to one field. */
function Answer({ field, value, large }: { field: FormatField; value: unknown; large: boolean }) {
  if (field.kind === "group" && value && typeof value === "object") {
    return (
      <div className="content-group">
        <ContentView fields={field.fields ?? []} content={value as Content} />
      </div>
    );
  }
  const text =
    typeof value === "boolean"
      ? value
        ? "Yes"
        : "No"
      : typeof value === "string" || typeof value === "number"
        ? String(value)
        : "";
  // Long text keeps its line breaks (improvements.css); an empty answer is said, not left as a gap.
  return text ? (
    <Text as="p" className="content-answer" size={large ? "xl" : undefined} weight={large ? "semibold" : undefined}>
      {text}
    </Text>
  ) : (
    <Text as="p" tone="faint">
      Empty
    </Text>
  );
}

/** The content, field by field, in the format's order. */
export function ContentView({ fields, content, lead = false }: Props) {
  return (
    <Stack gap="sm">
      {fields.map((f, at) => {
        const value = content[f.key ?? ""];
        const large = lead && at === 0 && f.kind === "text" && !f.long;
        return (
          <Stack key={f.key ?? at} gap="2xs">
            <Text size="xs" tone="muted">
              {f.label}
            </Text>
            {Array.isArray(value) && value.length > 0 ? (
              <ol className="content-list">
                {(value as unknown[]).map((v, i) => (
                  // oxlint-disable-next-line react/no-array-index-key -- answers have no identity but their position
                  <li key={i}>
                    <Answer field={f} value={v} large={false} />
                  </li>
                ))}
              </ol>
            ) : (
              <Answer field={f} value={value} large={large} />
            )}
          </Stack>
        );
      })}
    </Stack>
  );
}
