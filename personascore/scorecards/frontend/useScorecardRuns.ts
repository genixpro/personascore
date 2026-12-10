/**
 * Every run graded with one scorecard, at any of its revisions, newest first. The Score and History tabs share it,
 * so moving between them costs no request. A run's progress arrives over the project's event stream, which marks
 * the project's runs stale and this list with them (the key sits under theirs).
 */
import { useQuery } from "@tanstack/react-query";
import { api, keys } from "@/general/frontend/backend_api/client";
import { useProjectEvents } from "@/general/frontend/backend_api/live";
import { isActive } from "@/general/frontend/ui/display/JobProgress";

/** Runs pinned to any revision of the scorecard. */
export function useScorecardRuns(project: string, scorecardId: string) {
  const live = useProjectEvents(project);
  return useQuery({
    queryKey: keys.scorecardRuns(project, scorecardId),
    queryFn: () => api.scorecardRuns(project, scorecardId),
    // While the stream is not working, ask instead: every few seconds while a run is under way, so its state keeps
    // moving, and now and then otherwise, so the list does not go quietly out of date.
    refetchInterval: (query) => {
      if (live) return false;
      return query.state.data?.some((run) => isActive(run.job.state)) ? 3000 : 30_000;
    },
  });
}
