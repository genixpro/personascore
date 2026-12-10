/**
 * Improve's "Optimize content" section (`/p/:project/improve/optimize`): the project's optimizations, newest first,
 * each with what it optimizes, its best score so far and where it stands; and the way to start another.
 */
import { ScoreMark } from "@/general/frontend/ui/display/Measures";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import { useProjectEvents } from "@/general/frontend/backend_api/live";
import type { ContentOptimizationOut } from "@/general/frontend/backend_api/types";
import { Cell, Column, Row, Table, TableBody, TableHeader } from "@/general/frontend/ui/collections/Table";
import { Link } from "@/general/frontend/ui/controls/Link";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { formatDateTime } from "@/general/frontend/ui/display/format";
import { isActive } from "@/general/frontend/ui/display/JobProgress";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Empty, ErrorState, Loading, RefreshNotice } from "@/general/frontend/ui/layout/States";
import { Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { SectionNav } from "@/general/frontend/ui/screen/SectionNav";
import { jobStateMark } from "@/scorecards/frontend/format";
import { improveSections } from "@/scorecards/frontend/links";
import { optimizationHref, optimizeWizardHref } from "./links";

/** How far an optimization has got, in words: the round it is on, the final check, or how it ended. */
export function progressOf(
  o: Pick<ContentOptimizationOut, "rounds" | "rounds_done" | "final_check_completed" | "job">,
): string {
  if (o.job.state === "queued") return "Waiting to start";
  if (o.job.state === "failed") return o.rounds_done ? `Stopped after round ${o.rounds_done}` : "Stopped";
  if (o.job.state === "done") return o.final_check_completed ? "Best confirmed" : "Finished";
  return o.rounds_done >= o.rounds ? "Final check" : `Round ${o.rounds_done + 1} of ${o.rounds}`;
}

/** The section's screen. */
export function OptimizeScreen() {
  const { project = "" } = useParams();
  const live = useProjectEvents(project);
  const query = useQuery({
    queryKey: keys.optimizations(project),
    queryFn: () => api.optimizations(project),
    // Without the live stream, a list with work under way asks again so its scores and states keep up.
    refetchInterval: (q) => (!live && q.state.data?.some((o) => isActive(o.job.state)) ? 5000 : false),
  });
  const start = (
    <Link button="pri" href={optimizeWizardHref(project)}>
      Optimize content
    </Link>
  );
  const found = query.data ?? [];
  // A refresh that fails for a moment keeps the list it was refreshing; any other failure replaces it.
  const failed = query.isError && (!query.data || !transientReadFailure(query.error));
  return (
    <Page>
      <ScreenHeader
        title="Improve"
        explain="Write candidates for a piece of content, score them with your scorecards, and improve on the best."
        // One primary action a view: the empty state below carries it until there is a list to sit above.
        primary={found.length > 0 ? start : undefined}
      />
      <SectionNav screen="Improve" sections={improveSections(project)} />
      <RefreshNotice query={query} />
      {query.isPending ? (
        <Loading label="Loading optimizations" />
      ) : failed ? (
        <ErrorState
          title="The optimizations could not be loaded"
          error={query.error}
          onRetry={() => void query.refetch()}
        />
      ) : found.length === 0 ? (
        <Empty title="Nothing optimized yet" action={start}>
          Pick what to optimize: a hero, an ad, pricing or plain text. Choose the scorecards that judge it. We write
          candidates, score each one, and improve on the best over a few rounds.
        </Empty>
      ) : (
        <div className="table-wrap">
          <Table aria-label="Optimizations">
            <TableHeader>
              <Column isRowHeader>Name</Column>
              <Column>What</Column>
              <Column>Best score</Column>
              <Column>Progress</Column>
              <Column>State</Column>
              <Column>Started</Column>
            </TableHeader>
            <TableBody items={found}>
              {(o) => {
                const state = jobStateMark(o.job.state);
                return (
                  <Row id={o.id} href={optimizationHref(project, o.id)} textValue={o.name}>
                    <Cell>
                      <span className="row-link">{o.name}</span>
                    </Cell>
                    <Cell>{o.format_name}</Cell>
                    <Cell>
                      {o.best_score === null ? (
                        <Text tone="faint">No score</Text>
                      ) : (
                        <ScoreMark score={o.best_score} size="sm" confidence={o.best_agreement?.level} />
                      )}
                    </Cell>
                    <Cell>{progressOf(o)}</Cell>
                    <Cell>
                      <StatusMark tone={state.tone}>{state.label}</StatusMark>
                    </Cell>
                    <Cell>{formatDateTime(o.created_at)}</Cell>
                  </Row>
                );
              }}
            </TableBody>
          </Table>
        </div>
      )}
    </Page>
  );
}
