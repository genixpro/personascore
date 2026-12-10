/** The run's progress, its independent card results, and beside them the capture they share. */
import { useAddressParams, useAddressSelection } from "@/general/frontend/navigation/addresses";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useId } from "react";
import { useSearchParams } from "react-router";
import { api, errorMessage, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import { useProjectEvents } from "@/general/frontend/backend_api/live";
import type { ScoringEvidenceOut, ScoreRunDetailOut, Viewport } from "@/general/frontend/backend_api/types";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { formatDateTime, plural } from "@/general/frontend/ui/display/format";
import { isActive, JobProgress } from "@/general/frontend/ui/display/JobProgress";
import { Columns, Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Sheet, SheetFoot, SheetHeader } from "@/general/frontend/ui/paper/Sheet";
import { RefreshNotice, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { Fact, Facts, Heading, Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { formatCost, jobStateMark, pageName, scoringInputLabel } from "./format";
import { improveWizardHref, improvementHref, scorecardTabHref, scoringHref } from "./links";
import { OpenEvidenceButton, useEvidencePdf, type EvidencePdf } from "./evidencePdf";
import { RunCover } from "./RunCover";
import { CardScoreBox, RunResults, ScorecardUsed } from "./RunResults";

/** The screen sizes a page is captured at, in words. */
const VIEWPORTS: Record<Viewport, string> = { desktop: "Desktop screen", phone: "Phone screen" };

/** Loads the run and keeps it current, then hands it to RunView. */
export function ScoreRunScreen() {
  // The route always has both; the defaults only satisfy the type, and an empty id would be refused by the API.
  const { project: projectId = "", run: runId = "" } = useAddressParams();
  // The run's progress and each new evaluation arrive over the project's event stream, which marks this query
  // stale (liveEvents.ts: the "scores", "jobs" and "sites" topics all reach a run).
  const live = useProjectEvents(projectId);
  const query = useQuery({
    queryKey: keys.scoreRun(projectId, runId),
    queryFn: () => api.scoreRun(projectId, runId),
    // While the stream is not working, ask every few seconds for as long as the run is under way, so the progress
    // keeps moving. A finished run never changes, so it is not asked for again.
    refetchInterval: (q) => (!live && q.state.data && isActive(q.state.data.job.state) ? 3000 : false),
  });

  if (query.isPending) {
    return (
      <Page>
        <Loading layout="detail" label="Loading the run" />
      </Page>
    );
  }
  if (!query.data || (query.error && !transientReadFailure(query.error))) {
    return (
      <Page>
        <ErrorState title="This run could not be opened" error={query.error} onRetry={() => void query.refetch()} />
      </Page>
    );
  }
  return (
    <>
      <RunView projectId={projectId} run={query.data} />
      <RefreshNotice query={query} />
    </>
  );
}

/** The run's page for whatever state it is in. Each part below appears once the run has what it shows. */
function RunView({ projectId, run }: { projectId: string; run: ScoreRunDetailOut }) {
  const [params] = useSearchParams();
  const improvement = useAddressSelection("improvement", params.get("improvement"));
  const { job, evaluation_summaries: summaries, evidence: capture, evaluations, scoring_input: input } = run;
  const sourceLabel = pageName(scoringInputLabel(input));
  const medium = input.kind === "document" ? "Document" : VIEWPORTS[input.viewport];
  // Run results can display a persisted evaluation before the matching card summary catches up.
  const scored = summaries.filter(
    (card) =>
      card.score !== null ||
      evaluations.some((item) => item.scorecard_revision_id === card.scorecard_revision_id && item.score !== null),
  ).length;
  const single = summaries.length === 1 ? summaries[0] : undefined;
  const canImprove = Boolean(single && single.score !== null && job.state === "done");
  // Only a capture that worked has a PDF; the opener is given no capture otherwise, and no button is drawn.
  const pdf = useEvidencePdf(projectId, capture?.outcome === "ok" ? capture.id : null);
  // A shared result URL also leads back to the improvements that started from it or decided on it.
  const improvements = useQuery({
    queryKey: keys.improvements(projectId),
    queryFn: () => api.improvements(projectId),
    enabled: canImprove && !improvement,
  });
  const related =
    improvements.data?.filter(
      (item) => item.mode === "human" && (item.starting_version_id === run.id || item.decision?.version_id === run.id),
    ) ?? [];
  const state = jobStateMark(job.state);
  const cost = formatCost(job.cost_usd);
  // Only for the browser tab's title; the same query the overview uses, so it is usually cached, and its failure
  // costs the title one part.
  const project = useQuery({ queryKey: keys.project(projectId), queryFn: () => api.project(projectId) });

  return (
    // Printed, the page is the scorecard alone (Page.css).
    <Page print="sheet">
      <ScreenHeader
        label="Scoring run"
        title={sourceLabel}
        context={project.data?.name}
        // Up to the history this run belongs to; a panel run, scored with several cards, belongs to Scoring itself.
        trail={[
          { label: "Scoring", href: scoringHref(projectId) },
          ...(single
            ? [
                {
                  label: single.name,
                  href: scorecardTabHref(projectId, single.url_segment ?? single.scorecard_revision_id, "history"),
                },
              ]
            : []),
        ]}
        // A finished scorecard is a form to hand on: printed, or saved as a PDF from the same dialog.
        secondary={job.state === "done" && <Button onPress={() => window.print()}>Print scorecard</Button>}
        primary={
          improvement ? (
            <Link button="pri" href={improvementHref(projectId, improvement)}>
              Return to improvement
            </Link>
          ) : (
            canImprove && (
              <Link button="pri" href={improveWizardHref(projectId, "goal", run.url_segment ?? run.id)}>
                Start an improvement
              </Link>
            )
          )
        }
      >
        <Inline gap="sm">
          <StatusMark tone={state.tone}>{state.label}</StatusMark>
          <Text tone="muted" size="sm">
            Asked {formatDateTime(run.created_at)} · {medium} · {plural(summaries.length, "scorecard")}{" "}
            {run.judge_name && `· ${run.judge_name}`}
          </Text>
        </Inline>
      </ScreenHeader>

      {!improvement && related.length > 0 && (
        <Section title="Improvements">
          <Inline>
            {related.map((item) => (
              <Link key={item.id} href={improvementHref(projectId, item.url_segment ?? item.id)} icon="improve">
                {item.name}
              </Link>
            ))}
          </Inline>
        </Section>
      )}

      {/* What the run is doing and how far it has got: the kit's panel, with a scoring run's words. */}
      {isActive(job.state) && (
        <JobProgress
          job={job}
          title="Scoring in progress"
          barLabel="Scoring progress"
          queuedStage="The run is in the queue."
          note="You can leave this page: the run carries on, and its result will be here."
        />
      )}

      {job.state === "failed" && (
        // An alert: a run that fails while the person watches should be announced, not only drawn.
        <ErrorState title="This run did not finish">{job.error ?? "The run failed. Start it again."}</ErrorState>
      )}

      {/* The result, and beside it what it rests on. A run whose capture failed has no result: its capture's own
          account of the failure, or the cost alone, takes the row. */}
      {capture?.outcome === "ok" ? (
        <Columns layout="rail">
          <Sheet aria-label={single ? "Scorecard" : "Panel results"}>
            <SheetHeader
              // The screen's header names the page; the sheet is headed by what it was scored with.
              title={single ? single.name : "Panel results"}
              // Printed, the sheet is alone on the paper, so it carries the particulars itself.
              meta={
                <>
                  {sourceLabel} · {medium} · {formatDateTime(run.created_at)}
                </>
              }
              metaOn="paper"
              aside={
                single && <CardScoreBox card={single} evaluations={evaluations} passingScore={run.passing_score} />
              }
            >
              {single ? (
                <ScorecardUsed project={projectId} card={single} />
              ) : (
                <Text as="p" tone="muted">
                  {scored} of {plural(summaries.length, "scorecard")} scored
                </Text>
              )}
            </SheetHeader>
            <RunResults
              project={projectId}
              evaluationSummaries={summaries}
              evaluations={evaluations}
              passingScore={run.passing_score}
              pdf={pdf}
            />
            {job.state === "done" && (
              <SheetFoot on="paper">
                <span>Scored by Persona Score</span>
                <span>Completed {formatDateTime(job.finished_at ?? run.created_at)}</span>
              </SheetFoot>
            )}
          </Sheet>
          <EvidenceSection run={run} capture={capture} pdf={pdf} cost={cost} />
        </Columns>
      ) : capture ? (
        <EvidenceSection run={run} capture={capture} pdf={pdf} cost={cost} />
      ) : (
        // A run that failed before its capture still says what it cost, in a card of its own.
        cost && (
          <Panel padding="sm">
            <CostLine cost={cost} />
          </Panel>
        )
      )}
    </Page>
  );
}

/**
 * The capture the grading rests on, in a card beside the result: a preview of the captured page, the address that
 * answered, how much was taken, and the button that opens its PDF. A capture that left frames out says so, because
 * evidence can only come from what was captured. The run's cost is the card's faint last line: worth knowing, never
 * the point of the page.
 */
function EvidenceSection({
  run,
  capture,
  pdf,
  cost,
}: {
  run: ScoreRunDetailOut;
  capture: ScoringEvidenceOut;
  pdf: EvidencePdf;
  cost: string | null;
}) {
  const project = run.project_id;
  // Only a capture that worked has a PDF to open.
  const canOpen = capture.outcome === "ok";
  const input = run.scoring_input;
  const original = input.kind === "document" ? input : null;
  const web = capture.web_capture;
  // Fetch the original with project credentials before handing it to the browser.
  const download = useMutation({
    mutationFn: async () => {
      if (!original) return;
      const blob = await api.originalDocument(project, original.document_id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = original.filename;
      // Revoke after the browser has started consuming the private attachment.
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 30000);
    },
  });
  const heading = useId();
  return (
    // A card headed inside, like the sheet beside it, so the two start on one line.
    <Panel as="section" aria-labelledby={heading}>
      <Stack gap="md">
        <Inline justify="between" gap="sm">
          <Heading level={2} id={heading}>
            {original ? "Document" : "Web capture"}
          </Heading>
          {/* Opens at the first page; the buttons beside each judgment open at the page it rests on. */}
          {canOpen && <OpenEvidenceButton pdf={pdf} page={1} />}
        </Inline>
        {canOpen && run.has_cover && <RunCover project={project} run={run.id} size="lg" />}
        <Facts>
          {/* After redirects; the address asked for is the page's heading. */}
          <Fact label={original ? "Original file" : "Address that answered"}>
            {original?.filename ?? web?.final_url ?? web?.url}
          </Fact>
          <Fact label="Taken">{formatDateTime(capture.created_at)}</Fact>
          <Fact label={original ? "Pages" : "Frames"}>{capture.page_count}</Fact>
        </Facts>
        {original && (
          <Button isPending={download.isPending} onPress={() => download.mutate()}>
            Download original
          </Button>
        )}
        {download.error && <Text role="alert">{errorMessage(download.error)}</Text>}
        {web && web.frames_skipped > 0 && (
          <Text as="p" tone="muted" size="sm">
            This page is longer than one capture holds, so it was sampled along its length:{" "}
            {plural(web.frames_skipped, "scroll position")} between the frames{" "}
            {web.frames_skipped === 1 ? "was" : "were"} left out.
          </Text>
        )}
        {/* A capture that did not work has no PDF; the reason is the run's failure above, repeated here in place. */}
        {!canOpen && capture.detail && (
          <Text as="p" tone="muted" size="sm">
            {capture.detail}
          </Text>
        )}
        {cost && <CostLine cost={cost} />}
      </Stack>
    </Panel>
  );
}

/** The estimated model cost of a run, in faint type. */
function CostLine({ cost }: { cost: string }) {
  return (
    <Text as="p" tone="faint" size="sm">
      Estimated cost of this run's model calls: {cost}
    </Text>
  );
}
