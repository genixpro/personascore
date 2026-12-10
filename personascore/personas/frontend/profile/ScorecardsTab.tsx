/** The cards authored using this persona directly or through a committee. */
import { LastScore } from "@/general/frontend/ui/screen/ScoreReading";
import { referenceId } from "@/personas/frontend/PersonaOptions";
import { useQuery } from "@tanstack/react-query";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import type { ScorecardAuthoringSource, SourcePersonaOut } from "@/general/frontend/backend_api/types";
import { Link } from "@/general/frontend/ui/controls/Link";
import { PersonaChip } from "@/general/frontend/ui/display/Chips";
import { formatDate, plural } from "@/general/frontend/ui/display/format";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Rows, Panel } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Empty, ErrorState, Loading, RefreshNotice } from "@/general/frontend/ui/layout/States";
import { Text } from "@/general/frontend/ui/layout/Text";

/** A scorecard's page (scorecards/frontend/links.ts `scorecardHref`). */
export function scorecardPageHref(project: string, card: string): string {
  return `/p/${encodeURIComponent(project)}/scorecards/${encodeURIComponent(card)}`;
}

/** The scorecard wizard with this persona chosen as its source (scorecards/frontend/links.ts `scorecardWizardHref`). */
export function newScorecardHref(project: string, persona: string): string {
  return `/p/${encodeURIComponent(project)}/scorecards/new/start?persona=${encodeURIComponent(persona)}`;
}

/** The Scorecards tab. */
export function ScorecardsTab({ project, persona }: { project: string; persona: string }) {
  const query = useQuery({
    queryKey: keys.personaScorecards(project, persona),
    queryFn: () => api.scorecards(project, persona),
  });
  const create = (
    <Link button="sec" size="sm" href={newScorecardHref(project, persona)}>
      New scorecard
    </Link>
  );
  if (query.isPending) return <Loading layout="list" label="Loading the scorecards" />;
  if (!query.data || (query.error && !transientReadFailure(query.error)))
    return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.length === 0) {
    return (
      <>
        <RefreshNotice query={query} />
        <Empty title="No scorecards yet" action={create}>
          Create a scorecard based on this persona’s needs and research.
        </Empty>
      </>
    );
  }
  return (
    <Section
      title="Scorecards"
      level={2}
      count={query.data.length}
      note="Scorecards based on this persona or one of its committees."
      actions={create}
    >
      <RefreshNotice query={query} />
      <Panel padding="none">
        <Rows as="ul" data-scorecards="">
          {query.data.map((card) => (
            <li key={card.scorecard_revision_id}>
              <Stack gap="2xs">
                <Link href={scorecardPageHref(project, card.scorecard_revision_id)}>
                  <Text weight="semibold">{card.name}</Text>
                </Link>
                {card.last_score && <LastScore project={project} card={card} />}
                {card.description && (
                  <Text tone="muted" size="sm">
                    {card.last_score && <LastScore project={project} card={card} />}
                    {card.description}
                  </Text>
                )}
                <Inline gap="xs">
                  <Text tone="muted" size="sm">
                    Based on
                  </Text>
                  <Sources {...card} />
                </Inline>
                <Text tone="muted" size="sm">
                  {`Version ${card.revision_number} · ${plural(card.criteria_count, "criterion", "criteria")} · Updated ${formatDate(card.created_at)}`}
                </Text>
              </Stack>
            </li>
          ))}
        </Rows>
      </Panel>
    </Section>
  );
}

/** Display the card’s authoring source using names and persona chips. */
function Sources({
  authoring_source: source,
  source_personas,
  committee_name,
}: {
  authoring_source: ScorecardAuthoringSource;
  source_personas: SourcePersonaOut[];
  committee_name: string | null;
}) {
  if (source.kind === "committee" && source_personas.length === 0) {
    return (
      <Text tone="muted" size="sm">
        {committee_name ?? "a committee that no longer exists"}
      </Text>
    );
  }
  if (source.kind !== "personas" && source.kind !== "committee") {
    return (
      <Text tone="muted" size="sm">
        No source
      </Text>
    );
  }
  if (source_personas.length === 0) {
    return (
      <Text tone="muted" size="sm">
        personas no longer in the project
      </Text>
    );
  }
  return (
    <Inline as="span" gap="2xs">
      {source.kind === "committee" && committee_name && <Text tone="muted" size="sm">{`${committee_name}:`}</Text>}
      {source_personas.map((judge) => (
        <PersonaChip
          key={referenceId(judge.persona_ref, judge.persona_id)}
          name={judge.name}
          color={judge.color ?? undefined}
          character={judge.character}
        />
      ))}
    </Inline>
  );
}
