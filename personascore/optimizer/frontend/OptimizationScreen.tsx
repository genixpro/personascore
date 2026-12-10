/**
 * One optimization (`/p/:project/improve/optimize/:optimization`): how far it has got while it works, then the best
 * candidate, how it stands against the founder's own version, what the scorecards said, and every candidate it wrote.
 *
 * Two things are said carefully here, because a score from a model is noisy. The best candidate is only called
 * confirmed after the final check has judged it a second time, since the highest of many single scores flatters its
 * candidate. And it is only said to beat the founder's version when the two scores differ by more than two judgings
 * of the same content do (`outcome`, decided by the server).
 */
import { ScoreMark } from "@/general/frontend/ui/display/Measures";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import { useProjectEvents } from "@/general/frontend/backend_api/live";
import type {
  OptimizationCandidateOut,
  CandidateEvaluation,
  ContentOptimizationDetailOut,
} from "@/general/frontend/backend_api/types";
import { Disclosure } from "@/general/frontend/ui/collections/Disclosure";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { formatDateTime, plural } from "@/general/frontend/ui/display/format";
import { isActive, JobProgress } from "@/general/frontend/ui/display/JobProgress";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel, Rows } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { ErrorState, Loading, RefreshNotice } from "@/general/frontend/ui/layout/States";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { ConfirmDialog } from "@/general/frontend/ui/overlays/ConfirmDialog";
import { CopyText } from "@/general/frontend/ui/screen/CopyText";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { scoreRange, wholeScore } from "@/scorecards/frontend/format";
import { ContentView } from "./ContentView";
import { contentText, firstWords, toEditable } from "./fields";
import { optimizeHref, optimizeWizardHref } from "./links";
import { draftKey, freshDraft, loadDraft, type Draft } from "./OptimizeWizard";

/** Where a candidate came from, in a few words. */
function originOf(candidate: OptimizationCandidateOut): string {
  return candidate.origin === "starting" ? "Your version" : `Round ${candidate.round}`;
}

/** A candidate's score as shown: the figure, and its range once it has been judged more than once. */
function ScoreLine({ candidate }: { candidate: OptimizationCandidateOut }) {
  if (candidate.score === null) return <Text tone="faint">Not judged yet</Text>;
  return (
    <Inline gap="xs" align="baseline">
      <ScoreMark score={candidate.score} confidence={candidate.agreement?.level} />
      {candidate.checks > 1 && candidate.low !== null && candidate.high !== null && (
        <Text size="sm" tone="muted">
          {scoreRange(candidate.low, candidate.high)}
        </Text>
      )}
    </Inline>
  );
}

/** What the scorecards said about one candidate: every grading, with each question's score, evidence and suggestion. */
function GradingNotes({
  optimization,
  gradings,
}: {
  optimization: ContentOptimizationDetailOut;
  gradings: CandidateEvaluation[];
}) {
  const cards = new Map(optimization.scorecards.map((c) => [c.scorecard_revision_id, c.name]));
  const several = new Set(gradings.map((g) => g.check)).size > 1;
  if (gradings.length === 0) return <Text tone="muted">No scorecard has answered yet.</Text>;
  return (
    <Stack>
      {gradings.map((g) => (
        <Stack key={`${g.scorecard_revision_id}-${g.check}`} gap="xs">
          <Text weight="semibold">
            {cards.get(g.scorecard_revision_id) ?? "Scorecard"} · <ScoreMark score={g.score} size="sm" />
            {several ? (g.check === 1 ? " · first judging" : " · final check") : ""}
          </Text>
          <Rows>
            {g.criterion_results.map((q) => (
              <li key={q.criterion_id}>
                <Stack gap="2xs">
                  <Inline justify="between" align="baseline" wrap={false}>
                    <Text size="sm">{q.criterion_title}</Text>
                    <ScoreMark score={q.score} size="sm" />
                  </Inline>
                  <Text size="sm" tone="muted">
                    {q.evidence}
                  </Text>
                  <Text size="sm">To improve: {q.improvement}</Text>
                </Stack>
              </li>
            ))}
          </Rows>
        </Stack>
      ))}
    </Stack>
  );
}

/** The sentence on how the best stands against the founder's own version, once both were judged twice. */
function outcomeSentence(
  optimization: ContentOptimizationDetailOut,
  best: OptimizationCandidateOut,
  own: OptimizationCandidateOut,
): string | null {
  if (best.score === null || own.score === null) return null;
  const gap = Math.round(best.score) - Math.round(own.score);
  const points = plural(Math.abs(gap), "point");
  switch (optimization.outcome) {
    case "better":
      return `It scores ${points} above your version (${wholeScore(own.score)}). That is more than two judgings of the same content differ by, so the difference is real.`;
    case "within_noise":
      return `It scores ${points} above your version (${wholeScore(own.score)}), but two judgings of the same content differ by as much. Treat the two as equal.`;
    case "not_better":
      return "None of the candidates scored above your version.";
    case null:
      return null;
  }
}

/** The screen: progress, then the best candidate and everything behind it. */
export function OptimizationScreen() {
  const { project: projectId = "", optimization: id = "" } = useParams();
  const navigate = useNavigate();
  const [replaceDraft, setReplaceDraft] = useState(false);
  const live = useProjectEvents(projectId);
  const query = useQuery({
    queryKey: keys.optimization(projectId, id),
    queryFn: () => api.optimization(projectId, id),
    // Without the live stream, ask again while the job works, so candidates appear as they are judged.
    refetchInterval: (q) => (!live && q.state.data && isActive(q.state.data.job.state) ? 3000 : false),
  });
  if (query.isPending) {
    return (
      <Page>
        <Loading label="Loading the optimization" />
      </Page>
    );
  }
  // A refresh that fails for a moment keeps the result a founder is reading, with a notice beside it. A failure
  // that says the optimization is gone or out of reach replaces it.
  if (!query.data || (query.error && !transientReadFailure(query.error))) {
    return (
      <Page>
        <ErrorState
          title="The optimization could not be loaded"
          error={query.error}
          onRetry={() => void query.refetch()}
          action={
            <Link href={optimizeHref(projectId)} icon="back">
              All optimizations
            </Link>
          }
        />
      </Page>
    );
  }
  const o = query.data;
  const working = isActive(o.job.state);
  const best = o.candidates.find((c) => c.id === o.best_candidate_id);
  const own = o.candidates.find((c) => c.id === o.baseline_candidate_id);
  const judgedWith = o.scorecards.map((c) => c.name).join(", ");

  // The same format, goal and scorecards again, starting from the best there is: the next lap of the same work.
  const again = () => {
    if (!best) return;
    const draft: Draft = {
      ...freshDraft(),
      source: "again",
      format_name: o.format_name,
      rows: toEditable(o.fields),
      checked: o.fields,
      name: o.name,
      goal: o.goal,
      own: true,
      starting: best.content,
      scorecard_revision_ids: o.scorecards.map((c) => c.scorecard_revision_id),
      size: o.size,
    };
    try {
      sessionStorage.setItem(draftKey(projectId), JSON.stringify(draft));
    } catch {
      // Without storage the wizard simply opens empty.
    }
    setReplaceDraft(false);
    void navigate(optimizeWizardHref(projectId, "goal"));
  };

  const bestIsOwn = best !== undefined && best.id === own?.id;
  const heading = bestIsOwn
    ? "Your version scored highest"
    : o.final_check_completed
      ? "Best candidate"
      : working
        ? "Best so far"
        : "Best candidate, not confirmed";
  return (
    <Page>
      <ScreenHeader title={o.name} label="Optimization" trail={[{ label: "Improve", href: optimizeHref(projectId) }]}>
        {o.format_name} · judged with {judgedWith} · started {formatDateTime(o.created_at)}
      </ScreenHeader>
      <RefreshNotice query={query} />
      {working && (
        <JobProgress
          job={o.job}
          title="Optimizing"
          barLabel="Optimization progress"
          queuedStage="The optimization is in the queue."
          note="It takes a few minutes. You can leave this page; the result will be here when you come back."
        />
      )}
      {o.job.state === "failed" && (
        <Panel padding="sm">
          <Text role="alert">
            {o.job.error || "The optimization stopped before it finished."} Only the judging that was done was charged.
          </Text>
        </Panel>
      )}
      {best && (
        <Panel featured padding="lg">
          <Stack>
            <Inline justify="between" align="start">
              <Stack gap="2xs">
                <Heading level={2}>{heading}</Heading>
                <ScoreLine candidate={best} />
              </Stack>
              <CopyText text={() => contentText(o.fields, best.content)} label="Copy" />
            </Inline>
            <ContentView fields={o.fields} content={best.content} lead />
            {!bestIsOwn && best.idea && <Text tone="muted">What it tries: {best.idea}</Text>}
            {own && o.outcome && <Text>{outcomeSentence(o, best, own)}</Text>}
            {!o.final_check_completed && !working && (
              <Text tone="muted">
                The final check did not finish, so this rests on one judging. A single score can flatter a candidate.
              </Text>
            )}
            {!working && (
              <Inline>
                <Button onPress={() => (loadDraft(projectId).source ? setReplaceDraft(true) : again())}>
                  Optimize again from this one
                </Button>
              </Inline>
            )}
          </Stack>
        </Panel>
      )}
      {best && (
        <Section title="What the scorecards said about it">
          <Panel>
            <GradingNotes optimization={o} gradings={best.gradings} />
          </Panel>
        </Section>
      )}
      {o.candidates.length > 0 && (
        <Section title="Every candidate" count={o.candidates.length} note="Best first. The best few were judged twice.">
          <Panel padding="none">
            <Rows>
              {o.candidates.map((c, at) => {
                const words = firstWords(o.fields, c.content) || "Candidate";
                return (
                  <li key={c.id}>
                    <Stack gap="xs">
                      <Inline justify="between" align="start">
                        <Stack gap="2xs">
                          <Text weight="semibold">
                            {at + 1}. {words}
                          </Text>
                          <Text size="sm" tone="muted">
                            {originOf(c)}
                            {c.origin !== "starting" && c.idea ? ` · ${c.idea}` : ""}
                            {c.id === o.best_candidate_id ? " · Best" : ""}
                          </Text>
                        </Stack>
                        <ScoreLine candidate={c} />
                      </Inline>
                      <Disclosure title={`Candidate ${at + 1} in full, with the scorecards' notes`} look="link">
                        <Stack>
                          <ContentView fields={o.fields} content={c.content} />
                          <GradingNotes optimization={o} gradings={c.gradings} />
                        </Stack>
                      </Disclosure>
                    </Stack>
                  </li>
                );
              })}
            </Rows>
          </Panel>
        </Section>
      )}
      {replaceDraft && (
        <ConfirmDialog
          isOpen
          onOpenChange={setReplaceDraft}
          title="Replace your optimization draft?"
          confirmLabel="Replace draft"
          onConfirm={again}
        >
          <Text>This project has an unfinished optimization. Replacing its draft starts from this result.</Text>
        </ConfirmDialog>
      )}
    </Page>
  );
}
