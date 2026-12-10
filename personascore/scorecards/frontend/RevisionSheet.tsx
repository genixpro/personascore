/** Compare the same standalone scorecard on an improvement's starting version and a new version of the page. */
import { useQuery } from "@tanstack/react-query";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import type { ScoreRunDetailOut } from "@/general/frontend/backend_api/types";
import { Button } from "@/general/frontend/ui/controls/Button";
import { formatDate } from "@/general/frontend/ui/display/format";
import { Toolbar } from "@/general/frontend/ui/controls/Toolbar";
import { Inline, Spacer, Stack } from "@/general/frontend/ui/layout/Layout";
import { Rows } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { ErrorState, Loading, RefreshNotice } from "@/general/frontend/ui/layout/States";
import { Text } from "@/general/frontend/ui/layout/Text";
import { MarginNote } from "@/general/frontend/ui/paper/Marks";
import { Sheet, SheetBox, SheetFoot, SheetHeader } from "@/general/frontend/ui/paper/Sheet";
import { compareRuns, type Change } from "./compare";
import { scoringInputLabel, signedChange } from "./format";
import { ScoreFigure } from "@/general/frontend/ui/screen/ScoreReading";

export interface RevisionReviewProps {
  project: string;
  baseline: string;
  revision: string;
  /** The team's decision, once the improvement is decided; written at the foot of the sheet. */
  decision?: string | null;
}

/** Loads both runs and draws the sheet; while either loads or fails, says so in its place. */
export function RevisionReview({ project, baseline, revision, decision }: RevisionReviewProps) {
  const before = useQuery({
    queryKey: keys.scoreRun(project, baseline),
    queryFn: () => api.scoreRun(project, baseline),
  });
  const after = useQuery({
    queryKey: keys.scoreRun(project, revision),
    queryFn: () => api.scoreRun(project, revision),
  });
  const failed = [before, after].find((read) => read.isError && (!read.data || !transientReadFailure(read.error)));
  if (failed) {
    return (
      <Stack gap="md">
        <ErrorState
          title="The version review could not be loaded"
          error={failed.error}
          onRetry={() => void failed.refetch()}
        />
        {/* The decision is the team's own record; it stays readable when the runs cannot be loaded. */}
        {decision && <Text as="p">{decision}</Text>}
      </Stack>
    );
  }
  if (!before.data || !after.data) return <Loading layout="detail" label="Loading the version review" />;
  return (
    <Stack gap="sm">
      <RefreshNotice query={before} />
      <RefreshNotice query={after} />
      {/* A review is a form to hand on: printed, or saved as a PDF from the same dialog. The screen prints the sheet
          alone (its Page's print="sheet"), so this button stays off the paper. */}
      <Toolbar aria-label="Version review">
        <Spacer />
        <Button size="sm" onPress={() => window.print()}>
          Print review
        </Button>
      </Toolbar>
      {/* Keyed by the pair, so choosing another revision opens its sheet afresh on the persona who moved most. */}
      <RevisionSheet key={baseline + revision} baseline={before.data} revision={after.data} decision={decision} />
    </Stack>
  );
}

/** Show the card total and question changes when the two evaluations are comparable. */
export function RevisionSheet({
  baseline,
  revision,
  decision,
}: {
  baseline: ScoreRunDetailOut;
  revision: ScoreRunDetailOut;
  decision?: string | null;
}) {
  const comparison = compareRuns(baseline, revision);
  return (
    <Sheet aria-label="Version review">
      <SheetHeader
        title="Version review"
        meta={scoringInputLabel(revision.scoring_input)}
        aside={
          <Inline gap="sm">
            <RunBox label="Starting version" run={baseline} />
            <RunBox label="New version" run={revision} />
          </Inline>
        }
      >
        {comparison ? (
          <ChangeMark change={comparison.total} />
        ) : (
          <Text as="p">Compare runs using the same scorecard revision and grading settings.</Text>
        )}
      </SheetHeader>
      {comparison && (
        <Section title="Criterion by criterion">
          <Rows as="ul" ruledTop>
            {comparison.questions.map(({ id, question, before, after, change }) => (
              <li key={id}>
                <Stack gap="xs">
                  <Text weight="semibold">{question}</Text>
                  <Inline>
                    <span>
                      Starting <ScoreFigure {...before} />
                    </span>
                    <span>
                      New <ScoreFigure {...after} />
                    </span>
                    <ChangeMark change={change} />
                  </Inline>
                </Stack>
              </li>
            ))}
          </Rows>
        </Section>
      )}
      {decision && (
        <SheetFoot>
          <MarginNote label="Team decision" tone="pen">
            {decision}
          </MarginNote>
        </SheetFoot>
      )}
    </Sheet>
  );
}

/** Show the single card's score and range for one side of the comparison. */
function RunBox({ label, run }: { label: string; run: ScoreRunDetailOut }) {
  const card = run.evaluation_summaries[0];
  return (
    <SheetBox label={`${label} · ${formatDate(run.created_at)}`}>
      {card && card.score !== null ? <ScoreFigure {...card} score={card.score} /> : <Text>No score</Text>}
    </SheetBox>
  );
}

/** A delta is beyond noise only when the two ranges do not overlap. */
function ChangeMark({ change }: { change: Change }) {
  return (
    <Text>
      {signedChange(change.delta)}, {change.real ? "beyond noise" : "within noise"}
    </Text>
  );
}
