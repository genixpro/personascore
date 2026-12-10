/**
 * What content of a format consists of, read-only: each field's name, its limits in words and how many it takes.
 * The builder shows it as a preview while the fields are edited, and the wizard's last step as a reminder of what
 * will be written.
 */
import type { FormatField } from "@/general/frontend/backend_api/types";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Text } from "@/general/frontend/ui/layout/Text";
import { howMany, limitsOf } from "./fields";
import "./optimizer.css";

/** The fields, one under another; a group's own fields are set in under it. */
export function FormatOutline({ fields }: { fields: readonly FormatField[] }) {
  if (fields.length === 0) return <Text tone="muted">Name a field to see it here.</Text>;
  return (
    <ul className="format-outline">
      {fields.map((f, i) => {
        // A plain sentence of everything the field is held to; "Any text." when it is held to nothing.
        const rules = [howMany(f), limitsOf(f)].filter(Boolean).join(" ");
        return (
          // oxlint-disable-next-line react/no-array-index-key -- a field being typed has no key yet, only its place
          <li key={`${f.key ?? ""}-${i}`}>
            <Stack gap="2xs">
              <Text weight="semibold">{f.label}</Text>
              {f.kind === "group" ? (
                <>
                  {rules && (
                    <Text size="sm" tone="muted">
                      {rules}
                    </Text>
                  )}
                  <FormatOutline fields={f.fields ?? []} />
                </>
              ) : (
                <Text size="sm" tone="muted">
                  {rules || (f.kind === "yes_no" ? "Yes or no." : f.kind === "number" ? "Any number." : "Any text.")}
                </Text>
              )}
            </Stack>
          </li>
        );
      })}
    </ul>
  );
}
