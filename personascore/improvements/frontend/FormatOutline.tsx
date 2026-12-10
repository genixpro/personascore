/**
 * What content of a format consists of, read-only: each field's name, its limits in words and how many it takes.
 * The wizard's last step shows it as a reminder of what will be written. The builder's own list says the same of
 * each field in the same words (`rulesOf`).
 */
import type { FormatField } from "@/general/frontend/backend_api/types";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Text } from "@/general/frontend/ui/layout/Text";
import { rulesOf } from "./fields";
import "./improvements.css";

/** The fields, one under another; a group's own fields are set in under it. */
export function FormatOutline({ fields }: { fields: readonly FormatField[] }) {
  if (fields.length === 0) return <Text tone="muted">Name a field to see it here.</Text>;
  return (
    <ul className="format-outline">
      {fields.map((f, i) => {
        return (
          // oxlint-disable-next-line react/no-array-index-key -- a field being typed has no key yet, only its place
          <li key={`${f.key ?? ""}-${i}`}>
            <Stack gap="2xs">
              <Text weight="semibold">{f.label}</Text>
              {/* A plain sentence of everything the field is held to; "Any text." when it is held to nothing. */}
              <Text size="sm" tone="muted">
                {rulesOf(f)}
              </Text>
              {f.kind === "group" && <FormatOutline fields={f.fields ?? []} />}
            </Stack>
          </li>
        );
      })}
    </ul>
  );
}
