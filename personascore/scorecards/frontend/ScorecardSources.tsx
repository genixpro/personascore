/**
 * The optional persona or committee source displayed alongside a scorecard.
 */
import { referenceId } from "@/personas/frontend/PersonaOptions";
import type { ScorecardAuthoringSource, SourcePersonaOut } from "@/general/frontend/backend_api/types";
import { PersonaChip } from "@/general/frontend/ui/display/Chips";
import { Inline } from "@/general/frontend/ui/layout/Layout";
import { Text } from "@/general/frontend/ui/layout/Text";

/** Labels for the available authoring sources. */
export const SOURCE_LABELS = {
  personas: "A persona",
  none: "No source",
  committee: "A saved committee",
} as const;

/** Authoring metadata shared by the library and a scorecard’s details. */
interface Sources {
  authoring_source: ScorecardAuthoringSource;
  source_personas: SourcePersonaOut[];
  /** The saved committee's name when the card names one that still exists. */
  committee_name?: string | null;
}

/** The source name for displays without persona chips. */
export function sourceText({ authoring_source: source, source_personas, committee_name }: Sources): string {
  if (source.kind === "committee") return committee_name ?? "A committee that no longer exists";
  if (source.kind !== "personas") return SOURCE_LABELS[source.kind ?? "none"];
  if (source_personas.length === 0) return "Personas no longer in the project";
  return source_personas.map((j) => j.name).join(", ");
}

/** Show the optional persona or committee source. */
export function ScorecardSources(card: Sources) {
  const { authoring_source: source, source_personas, committee_name } = card;
  const named = source.kind === "personas" || source.kind === "committee";
  if (!named || source_personas.length === 0) {
    return (
      <Text tone="muted" size="sm">
        {sourceText(card)}
      </Text>
    );
  }
  return (
    <Inline as="span" gap="2xs">
      {source.kind === "committee" && committee_name && <Text tone="muted" size="sm">{`${committee_name}:`}</Text>}
      {source_personas.map((j) => (
        <PersonaChip
          key={referenceId(j.persona_ref, j.persona_id)}
          name={j.name}
          color={j.color ?? undefined}
          character={j.character}
        />
      ))}
    </Inline>
  );
}
