/** Named improvement goals keep the team's baseline, revision and decision together across visits. */
import { ScoreMark } from "@/general/frontend/ui/display/Measures";
import { useAddressParams, useAddressSelection } from "@/general/frontend/navigation/addresses";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import type { ImprovementLoopOut, ScoreRunOut } from "@/general/frontend/backend_api/types";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { formatDateTime } from "@/general/frontend/ui/display/format";
import { Form, Select, TextArea, TextField } from "@/general/frontend/ui/forms/fields";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel, Rows } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Empty, ErrorState, Loading, RefreshNotice } from "@/general/frontend/ui/layout/States";
import { Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { SectionNav } from "@/general/frontend/ui/screen/SectionNav";
import { letterGrade, sameScoringInput, scoringInputLabel, wholeScore } from "./format";
import { RevisionReview } from "./RevisionSheet";
import { improveHref, improveSections, loopHref, scorecardTabHref, scoreRunHref, scoringHref } from "./links";

/**
 * Page and date distinguish captures of the same address in both baseline and revision pickers; the score and
 * its grade say how each did, so the founder can pick the run they mean without opening it.
 */
function runOptions(runs: ScoreRunOut[]) {
  return runs.map((run) => {
    const score = cardScore(run);
    const grade = score === null ? "" : ` · ${wholeScore(score)}, ${letterGrade(score, run?.passing_score)}`;
    return { id: run.id, label: `${scoringInputLabel(run.scoring_input)} · ${formatDateTime(run.created_at)}${grade}` };
  });
}

/** A completed single-card score can be used for an improvement loop. */
function cardScore(run: ScoreRunOut | undefined): number | null {
  return run?.evaluation_summaries.length === 1 ? (run.evaluation_summaries[0].score ?? null) : null;
}

/** The recorded score and its agreement for this run. */
function RunScore({ run }: { run: ScoreRunOut | undefined }) {
  const score = cardScore(run);
  if (score === null) return null;
  return <ScoreMark score={score} size="sm" confidence={run?.evaluation_summaries[0].agreement?.level} />;
}

/**
 * The baseline and revised scores, each with its own agreement level.
 */
function ScoreChange({ baseline, revision }: { baseline: ScoreRunOut | undefined; revision: ScoreRunOut | undefined }) {
  const before = cardScore(baseline);
  const after = cardScore(revision);
  if (before === null) return null;
  return (
    <Inline gap="xs">
      <RunScore run={baseline} />
      {after !== null && (
        <>
          <span aria-hidden="true">→</span>
          <span className="visually-hidden">to </span>
          <RunScore run={revision} />
        </>
      )}
    </Inline>
  );
}

/** Use project-scoped records so a teammate reopening Improve sees the same next action. */
export function ImproveScreen() {
  const { project = "" } = useAddressParams();
  const [params] = useSearchParams();
  const loops = useQuery({ queryKey: keys.improvementLoops(project), queryFn: () => api.improvementLoops(project) });
  const runs = useQuery({
    queryKey: keys.scoreRuns(project),
    queryFn: () => api.scoreRuns(project),
    staleTime: 0,
    refetchInterval: 30000,
  });
  const scores = runs.data?.filter((run) => cardScore(run) !== null && run.job.state === "done") ?? [];
  const focused = useAddressSelection("loop", params.get("loop"));
  const initialBaseline = useAddressSelection("baseline", params.get("baseline"));
  const goals = focused ? loops.data?.filter((loop) => loop.id === focused) : loops.data;
  const issue = [loops, runs].find((read) => read.isError && (!read.data || !transientReadFailure(read.error)));
  return (
    // Printed, a loop with a revision review is the review alone (Page.css); the list prints as it is.
    <Page print="sheet">
      {focused ? (
        // One loop is an item of Improve: headed by its goal, with the trail back to every loop.
        <ScreenHeader
          trail={[{ label: "Improve", href: improveHref(project) }]}
          label="Loop"
          title={goals?.[0]?.goal ?? "Loop"}
        />
      ) : (
        <>
          <ScreenHeader title="Improve" explain="Track a change from its first score to your team's decision." />
          <SectionNav screen="Improve" sections={improveSections(project)} />
        </>
      )}
      <RefreshNotice query={loops} />
      <RefreshNotice query={runs} />
      {issue ? (
        <ErrorState
          title="Improvement work could not be loaded"
          error={issue.error}
          onRetry={() => void issue.refetch()}
        />
      ) : !goals || !runs.data ? (
        <Loading layout="detail" label="Loading improvement work" />
      ) : (
        <>
          {focused && goals[0] && <LoopView key={goals[0].id} project={project} loop={goals[0]} scores={scores} />}
          {!focused && (
            <LoopList
              title="Active loops"
              project={project}
              scores={scores}
              goals={goals.filter((loop) => !loop.decision)}
            />
          )}
          {focused && !goals.length && (
            <Empty title="Loop unavailable">This goal could not be found in this project.</Empty>
          )}
          {!focused && (
            <Section title="Start a loop">
              {scores.length ? (
                <StartForm
                  key={project + params.toString()}
                  project={project}
                  scores={scores}
                  initial={initialBaseline}
                />
              ) : (
                <Empty
                  title="Start with a baseline score"
                  action={
                    <Link button="pri" href={scoringHref(project)}>
                      Score a page
                    </Link>
                  }
                >
                  Score the page you want to improve, then choose a finding to work on.
                </Empty>
              )}
            </Section>
          )}
          {!focused && (
            <LoopList
              title="Completed loops"
              project={project}
              scores={scores}
              goals={goals.filter((loop) => loop.decision)}
            />
          )}
        </>
      )}
    </Page>
  );
}

/** Only later scores of this page can be attached as the revision. The server rechecks this at save. */
function revisionsFor(scores: ScoreRunOut[], baselineId: string) {
  const baseline = scores.find((run) => run.id === baselineId);
  return scores.filter(
    (run) =>
      baseline &&
      sameScoringInput(run.scoring_input, baseline.scoring_input) &&
      run.scorecard_revision_ids[0] === baseline.scorecard_revision_ids[0] &&
      run.judge_id === baseline.judge_id &&
      (!run.judge || !baseline.judge || JSON.stringify(run.judge) === JSON.stringify(baseline.judge)) &&
      Date.parse(run.created_at) > Date.parse(baseline.created_at),
  );
}

/** The landing page lists named work. Editing belongs on the goal the founder opens. */
function LoopList({
  title,
  project,
  goals,
  scores,
}: {
  title: string;
  project: string;
  goals: ImprovementLoopOut[];
  scores: ScoreRunOut[];
}) {
  if (!goals.length) return null;
  return (
    <Section title={title}>
      <Panel padding="none">
        <Rows>
          {goals.map((loop) => {
            const revisions = revisionsFor(scores, loop.baseline_run_id);
            // A finished loop compares with the revision the team decided on; an open one with the latest scored.
            const revision = loop.decision
              ? scores.find((run) => run.id === loop.decision?.comparison_run_id)
              : revisions[0];
            return (
              <li key={loop.id}>
                <Inline justify="between">
                  <Inline gap="sm">
                    <Link href={loopHref(project, loop.url_segment ?? loop.id)}>{loop.goal}</Link>
                    <ScoreChange baseline={scores.find((run) => run.id === loop.baseline_run_id)} revision={revision} />
                  </Inline>
                  {!loop.decision && (
                    <Text size="sm" tone="muted">
                      {revisions.length ? "Review revised score" : "Score revised page"}
                    </Text>
                  )}
                </Inline>
              </li>
            );
          })}
        </Rows>
      </Panel>
    </Section>
  );
}

/** Name the goal explicitly so ordinary scores never appear as tracked work. */
function StartForm({ project, scores, initial }: { project: string; scores: ScoreRunOut[]; initial: string | null }) {
  const navigate = useNavigate();
  const cache = useQueryClient();
  const [goal, setGoal] = useState("");
  const [baseline, setBaseline] = useState(
    initial ? (scores.find((run) => run.id === initial)?.id ?? "") : (scores[0]?.id ?? ""),
  );
  // Refresh the project list after the server has stored the goal for the team.
  const start = useMutation({
    mutationFn: () => api.createImprovementLoop(project, { goal, baseline_run_id: baseline }),
    onSuccess: async (loop) => {
      setGoal("");
      await cache.invalidateQueries({ queryKey: keys.improvementLoops(project) });
      void navigate(loopHref(project, loop.url_segment ?? loop.id));
    },
  });
  return (
    <Panel>
      <Form
        onSubmit={(e) => {
          e.preventDefault();
          if (!start.isPending) start.mutate();
        }}
      >
        <TextField
          label="Improvement goal"
          value={goal}
          onChange={setGoal}
          placeholder="Make pricing clear to procurement"
          maxLength={160}
          isRequired
        />
        <Select
          label="Baseline score"
          placeholder="Choose a completed score"
          value={baseline}
          options={runOptions(scores)}
          onChange={(v) => setBaseline(String(v))}
        />
        {start.isError && <ErrorState title="The loop could not be started" error={start.error} />}
        <Inline>
          <Button type="submit" variant="pri" isPending={start.isPending} isDisabled={!goal.trim() || !baseline}>
            Start a loop
          </Button>
        </Inline>
      </Form>
    </Panel>
  );
}

/** Keep both original results accessible, and record a human decision after reviewing a later run. */
function LoopView({ project, loop, scores }: { project: string; loop: ImprovementLoopOut; scores: ScoreRunOut[] }) {
  const baseline = scores.find((run) => run.id === loop.baseline_run_id);
  const revisions = revisionsFor(scores, loop.baseline_run_id);
  const [selected, setSelected] = useState("");
  const revision = selected || revisions[0]?.id || "";
  const [decision, setDecision] = useState("");
  // A conflicting decision from another teammate also refreshes the saved outcome.
  const cache = useQueryClient();
  const finish = useMutation({
    mutationFn: () => api.recordImprovementDecision(project, loop.id, { comparison_run_id: revision, note: decision }),
    onSettled: () => cache.invalidateQueries({ queryKey: keys.improvementLoops(project) }),
  });
  // The revision is scored with the baseline's scorecard, since only evaluations of the same card compare
  // (compare.ts). A baseline from before every score used a card goes to Scoring to choose one.
  const input = baseline?.scoring_input;
  const document = input?.kind === "document";
  const url = input?.kind === "web" ? input.url : null;
  const context = { url, loop: loop.id, document };
  const scorePage = baseline?.scorecard_revision_ids[0]
    ? scorecardTabHref(
        project,
        baseline.evaluation_summaries[0]?.url_segment ?? baseline.scorecard_revision_ids[0],
        "score",
        context,
      )
    : `${scoringHref(project)}?${new URLSearchParams({ loop: loop.id, ...(url ? { url } : {}) }).toString()}`;
  const baselineRow = (
    <Inline>
      <Link
        href={scoreRunHref(project, loop.baseline_run_id) + "?loop=" + encodeURIComponent(loop.id)}
        iconEnd="forward"
      >
        View baseline
      </Link>
      {baseline && <Text tone="muted">{scoringInputLabel(baseline.scoring_input)}</Text>}
      <RunScore run={baseline} />
    </Inline>
  );
  // The goal is the screen's title (ImproveScreen), so the loop's section is named by where it stands.
  const title = loop.decision ? "Completed loop" : "Active loop";
  // The revision review is a paper sheet, the view's featured surface, so it sits on the page between the loop's
  // cards rather than inside one: cards do not nest (docs/design/visual-system.md).
  if (loop.decision)
    return (
      <Section title={title}>
        <Panel>
          <Stack>
            {baselineRow}
            <Inline>
              <Link
                href={scoreRunHref(project, loop.decision.comparison_run_id) + "?loop=" + encodeURIComponent(loop.id)}
                iconEnd="forward"
              >
                View revision
              </Link>
              <RunScore run={scores.find((run) => run.id === loop.decision?.comparison_run_id)} />
            </Inline>
          </Stack>
        </Panel>
        {/* The revision decided on, beside its baseline, with the decision written at the foot. */}
        <RevisionReview
          project={project}
          baseline={loop.baseline_run_id}
          revision={loop.decision.comparison_run_id}
          decision={loop.decision.note}
        />
      </Section>
    );
  const scoreRevised = (
    <Inline>
      <Link button="sec" href={scorePage}>
        {document ? "Score revised document" : "Score revised page"}
      </Link>
    </Inline>
  );
  if (revisions.length === 0)
    return (
      <Section title={title}>
        <Panel>
          <Stack>
            {baselineRow}
            {scoreRevised}
          </Stack>
        </Panel>
      </Section>
    );
  return (
    <Section title={title}>
      <Form
        onSubmit={(e) => {
          e.preventDefault();
          if (!finish.isPending) finish.mutate();
        }}
      >
        <Panel>
          <Stack>
            {baselineRow}
            {scoreRevised}
            <Select
              label="Revised score"
              value={revision}
              options={runOptions(revisions)}
              onChange={(v) => setSelected(String(v))}
            />
          </Stack>
        </Panel>
        {/* The chosen revision beside its baseline, read before the team decides. */}
        {revision && <RevisionReview project={project} baseline={loop.baseline_run_id} revision={revision} />}
        <Panel>
          <Stack>
            <Link href={scoreRunHref(project, revision) + "?loop=" + encodeURIComponent(loop.id)} iconEnd="forward">
              Review revised score
            </Link>
            <TextArea
              label="What did you decide?"
              value={decision}
              onChange={setDecision}
              isRequired
              maxLength={2000}
            />
            {finish.isError && <ErrorState title="The decision could not be saved" error={finish.error} />}
            <Inline>
              <Button type="submit" variant="pri" isDisabled={!decision.trim()} isPending={finish.isPending}>
                Save decision
              </Button>
            </Inline>
          </Stack>
        </Panel>
      </Form>
    </Section>
  );
}
