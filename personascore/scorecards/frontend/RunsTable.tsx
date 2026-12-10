/**
 * The project's recent scoring runs or one card's history. Each row opens its run.
 */
import { ScoreFigure } from "@/general/frontend/ui/screen/ScoreReading";
import type { ScoreRunOut } from "@/general/frontend/backend_api/types";
import { Cell, Column, Row, Table, TableBody, TableHeader } from "@/general/frontend/ui/collections/Table";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { formatDateTime } from "@/general/frontend/ui/display/format";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Text } from "@/general/frontend/ui/layout/Text";
import { jobStateMark } from "./format";
import { RunCover } from "./RunCover";
import { scoreRunHref } from "./links";

interface RunsTableProps {
  projectId: string;
  runs: readonly ScoreRunOut[];
  /**
   * The current revision of the card whose history this is. A run graded with another revision says so under its
   * page, since its questions may differ from the ones the card asks now.
   */
  current?: string;
  scorecard_id?: string;
}

/** The runs, each row opening its run. */
export function RunsTable({ projectId, runs, current, scorecard_id }: RunsTableProps) {
  return (
    <div className="table-wrap">
      <Table aria-label="Scoring runs">
        <TableHeader>
          <Column isRowHeader>When</Column>
          <Column>Source</Column>
          <Column>{scorecard_id ? "Score" : "Scorecards scored"}</Column>
          <Column>State</Column>
        </TableHeader>
        <TableBody items={runs}>
          {(run) => {
            const label = run.scoring_input.kind === "document" ? run.scoring_input.filename : run.scoring_input.url;
            const when = formatDateTime(run.created_at);
            const card = run.evaluation_summaries.find((result) => result.scorecard_id === scorecard_id);
            const state = jobStateMark(run.job.state);
            const earlier = current !== undefined && card !== undefined && card.scorecard_revision_id !== current;
            const scored = run.evaluation_summaries.filter((result) => result.score !== null).length;
            return (
              // textValue: the row's children are markup, so React Aria needs plain text for type-ahead and its
              // accessible label.
              <Row id={run.id} href={scoreRunHref(projectId, run.url_segment ?? run.id)} textValue={`${when} ${label}`}>
                <Cell>
                  <span className="row-link">{when}</span>
                </Cell>
                {/* Plain text, not a link: the whole row already opens the run, and a link inside it would send a
                    click meant for the row to another site. */}
                <Cell>
                  <Inline wrap={false} gap="sm">
                    {run.has_cover && <RunCover key={projectId + run.id} project={projectId} run={run.id} />}
                    <Stack gap="2xs" align="start">
                      {label}
                      {earlier && (
                        <Text size="sm" tone="muted">
                          Earlier revision of this scorecard
                        </Text>
                      )}
                    </Stack>
                  </Inline>
                </Cell>
                <Cell>
                  {scorecard_id ? (
                    card && card.score !== null ? (
                      <ScoreFigure {...card} score={card.score} />
                    ) : (
                      <Text tone="faint">No score</Text>
                    )
                  ) : (
                    `${scored} of ${run.evaluation_summaries.length}`
                  )}
                </Cell>
                <Cell>
                  <StatusMark tone={state.tone}>{state.label}</StatusMark>
                </Cell>
              </Row>
            );
          }}
        </TableBody>
      </Table>
    </div>
  );
}
