/**
 * Workspace → Judges (docs/design/v1.md): each Judge drawn as the panel it is. A row per model shows its character,
 * how hard it thinks and a block for every score it gives, beside what a card costs. Owners build a Judge from the
 * first row and edit their own with the pencil; both open JudgeEditor.tsx.
 */
import { useQuery } from "@tanstack/react-query";
import type { JudgeView } from "@/general/frontend/backend_api/types";
import { useAddressParams, useAddressSegment } from "@/general/frontend/navigation/addresses";
import { AddTile } from "@/general/frontend/ui/controls/AddTile";
import { IconLink } from "@/general/frontend/ui/controls/IconButton";
import { EffortMeter, ModelFace, modelName, ScoreBlocks } from "@/general/frontend/ui/display/ModelFace";
import { plural } from "@/general/frontend/ui/display/format";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { CardPrice, isBuiltIn, judgesQuery } from "./JudgeParts";
import { judgeHref } from "./links";

export function JudgesScreen() {
  const { workspace = "" } = useAddressParams();
  const segment = useAddressSegment("workspace", workspace);
  const query = useQuery(judgesQuery(workspace));
  const library = query.data;
  return (
    <Page>
      <ScreenHeader title="Judges" explain="Each block is one score. A result is the average of every block.">
        {library && (
          <Text size="xs" tone="faint">
            {library.version.startsWith("benchmark/")
              ? `Benchmark measured ${library.version.split("/")[1]}`
              : `Prices effective ${library.version}`}
          </Text>
        )}
      </ScreenHeader>
      {query.isError ? (
        <ErrorState title="Judges could not be loaded" error={query.error} onRetry={() => void query.refetch()} />
      ) : !library ? (
        <Loading layout="list" label="Loading Judges" />
      ) : (
        <Stack as="ul" gap="md" aria-label="Judges">
          {library.owner && Object.keys(library.models).length > 0 && (
            <AddTile view="stack" href={judgeHref(segment, "new", "models")}>
              Build a Judge
            </AddTile>
          )}
          {library.judges.map((item) => (
            <JudgeCard
              key={item.id}
              item={item}
              editHref={library.owner && !isBuiltIn(item) ? judgeHref(segment, item.id, "models") : undefined}
            />
          ))}
        </Stack>
      )}
    </Page>
  );
}

function JudgeCard({ item, editHref }: { item: JudgeView; editHref?: string }) {
  const { models, criteria_per_call: criteria } = item.config;
  return (
    <Panel as="li" className="judge-card">
      <div className="judge-card-name">
        <Heading level={2}>{item.name}</Heading>
        <Text size="sm" tone="muted">
          {plural(criteria, "criterion", "criteria")} per request
        </Text>
      </div>
      <ul className="judge-card-panel" aria-label={`${item.name} panel`}>
        {/* The order is the Judge's own, which is also the order of the scores in a report. */}
        {models.map((entry, i) => (
          // The list is never reordered here, and a model may be on it twice, so the place is part of the key.
          <li key={`${entry.model} ${i + 1}`}>
            <span className="judge-model">
              <ModelFace model={entry.model} effort={entry.effort} />
              <Text weight="semibold">{modelName(entry.model)}</Text>
            </span>
            <EffortMeter effort={entry.effort} />
            <ScoreBlocks model={entry.model} count={entry.repeats} />
          </li>
        ))}
      </ul>
      {item.credits_per_scorecard === null ? (
        <Text tone="muted">Pricing unavailable</Text>
      ) : (
        <CardPrice credits={item.credits_per_scorecard} />
      )}
      <span className="judge-card-edit">
        {editHref && <IconLink glyph="edit" label={`Edit ${item.name}`} href={editHref} />}
      </span>
    </Panel>
  );
}
