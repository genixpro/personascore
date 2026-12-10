/**
 * The kit's JobProgress: what a piece of long-running work (a scoring run, a persona's research) is doing and how
 * far it has got, and the rule for when there is progress to show. One look and one behaviour wherever a job is
 * followed; each screen passes the words for its own kind of work.
 */
import { useId } from "react";
import type { JobOut, JobState } from "@/general/frontend/backend_api/types";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { plural } from "./format";
import "./JobProgress.css";

/** Whether a job is still to finish, which is when a screen shows its progress and keeps asking for news. */
export function isActive(state: JobState): boolean {
  return state === "queued" || state === "running";
}

export interface JobProgressProps {
  /** The job as the API sends it. Show the panel only while the job is active (`isActive`). */
  job: Pick<JobOut, "state" | "stage" | "done" | "total">;
  /** The heading while the job works: "Scoring in progress". A queued job is headed "Waiting to start". */
  title: string;
  /** The progress bar's name for a screen reader: "Scoring progress". */
  barLabel: string;
  /** Said in place of a stage while the job waits its turn: "The run is in the queue." */
  queuedStage: string;
  /** The closing sentence, after the step count: what happens if the reader leaves, and where the result will be. */
  note: string;
  /** The heading's level in the page outline: 2 (the default) on the page itself, 3 inside one of its sections. */
  level?: 2 | 3;
}

/**
 * A panel with the job's stage in words, a progress bar and the step it is on. The stage line is a live region,
 * so a screen reader hears each new stage without the page stealing focus.
 */
export function JobProgress({ job, title, barLabel, queuedStage, note, level = 2 }: JobProgressProps) {
  const queued = job.state === "queued";
  // The step being worked on is the one after those finished, and never past the last.
  const step = Math.min(job.done + 1, job.total);
  const titleId = useId();
  return (
    // A section named by its heading, so the progress is a landmark a screen reader can jump to.
    <Panel as="section" padding="lg" aria-labelledby={titleId}>
      <Stack gap="sm">
        <Heading level={level} id={titleId}>
          {queued ? "Waiting to start" : title}
        </Heading>
        <Text as="p" role="status">
          {job.stage || (queued ? queuedStage : "Working")}
        </Text>
        {/* A native progress element is announced as a progress bar with its value. Without a total (not known
            yet) it is drawn as busy rather than as empty. */}
        {job.total > 0 ? (
          <progress className="job-progress" aria-label={barLabel} value={job.done} max={job.total} />
        ) : (
          <progress className="job-progress" aria-label={barLabel} />
        )}
        <Text as="p" tone="muted" size="sm">
          {job.total > 0 && (queued ? `${plural(job.total, "step")} to go. ` : `Step ${step} of ${job.total}. `)}
          {note}
        </Text>
      </Stack>
    </Panel>
  );
}
