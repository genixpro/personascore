/**
 * A scorecard's History tab: every page scored with this card, finished or not, newest first. History follows the
 * card across its edits, so a run graded with an earlier revision is listed too, marked as such.
 */
import { transientReadFailure } from "@/general/frontend/backend_api/client";
import type { CardDetail } from "@/general/frontend/backend_api/types";
import { Link } from "@/general/frontend/ui/controls/Link";
import { RefreshNotice, Empty, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { scorecardTabHref } from "./links";
import { RunsTable } from "./RunsTable";
import { useScorecardRuns } from "./useScorecardRuns";

/** The card's runs, or why there are none to show. */
export function ScorecardHistoryTab({ project, card }: { project: string; card: CardDetail }) {
  const runs = useScorecardRuns(project, card.scorecard_id);
  if (runs.isPending) return <Loading layout="list" label="Loading scores" />;
  if (!runs.data || (runs.error && !transientReadFailure(runs.error)))
    return <ErrorState title="Scores could not be loaded" error={runs.error} onRetry={() => void runs.refetch()} />;
  if (runs.data.length === 0)
    return (
      <>
        <RefreshNotice query={runs} />
        <Empty
          title="No pages scored with this scorecard yet"
          action={
            <Link button="pri" size="sm" href={scorecardTabHref(project, card.current_revision_id, "score")}>
              Score a page
            </Link>
          }
        />
      </>
    );
  return (
    <>
      <RefreshNotice query={runs} />
      <RunsTable
        projectId={project}
        runs={runs.data}
        current={card.current_revision_id}
        scorecard_id={card.scorecard_id}
      />
    </>
  );
}
