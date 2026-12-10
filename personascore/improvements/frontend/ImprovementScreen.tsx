/**
 * One improvement (`/p/:project/improve/:improvement`, docs/design/improve.md): its versions, how the best stands
 * against the starting version, and the team's decision. What else it shows depends on who makes the new versions.
 *
 * You revise: the starting score and every later score of the same page with the same scorecard, best first. One
 * of them is laid beside the starting version on the review sheet, and the team records what it decided.
 *
 * AI writes: how far the work has got while it runs, then the best version written, how it stands against the
 * founder's own version, what the scorecards said, and every version written.
 *
 * Two things are said carefully, because a score from a model is noisy. The best written version is only called
 * confirmed after the final check has judged it a second time, since the highest of many single scores flatters
 * its version. And a version is only said to beat the starting one when the two scores differ by more than two
 * judgings of the same content do (`outcome`, decided by the server; the review sheet says the same of a page).
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import { useProjectEvents } from "@/general/frontend/backend_api/live";
import type { VersionEvaluation, ImprovementDetailOut, VersionOut } from "@/general/frontend/backend_api/types";
import { Disclosure } from "@/general/frontend/ui/collections/Disclosure";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { formatDateTime, plural } from "@/general/frontend/ui/display/format";
import { isActive, JobProgress } from "@/general/frontend/ui/display/JobProgress";
import { ScoreMark } from "@/general/frontend/ui/display/Measures";
import { Form, Select, TextArea } from "@/general/frontend/ui/forms/fields";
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
import { scorecardTabHref, scoreRunHref, scoringHref } from "@/scorecards/frontend/links";
import { RevisionReview } from "@/scorecards/frontend/RevisionSheet";
import { ContentView } from "./ContentView";
import { contentText, firstWords, toEditable } from "./fields";
import { KIND_LABEL } from "./ImproveScreen";
import { draftKey, freshDraft, loadDraft, type Draft } from "./ImprovementWizard";
import { improveHref, improveWizardHref } from "./links";

const NOTE_MAX = 2000;

/** Where a version came from, in a few words. */
function originOf(version: VersionOut, mode: ImprovementDetailOut["mode"]): string {
  if (version.origin === "starting") return mode === "ai" ? "Your version" : "Starting version";
  return version.origin === "revised" ? "New version" : `Round ${version.round}`;
}

/** A version's score as shown: the figure, and its range once it has been judged more than once. */
function ScoreLine({ version }: { version: VersionOut }) {
  if (version.score === null) return <Text tone="faint">Not judged yet</Text>;
  return (
    <Inline gap="xs" align="baseline">
      <ScoreMark score={version.score} confidence={version.agreement?.level} />
      {version.checks > 1 && version.low !== null && version.high !== null && (
        <Text size="sm" tone="muted">
          {scoreRange(version.low, version.high)}
        </Text>
      )}
    </Inline>
  );
}

/** What the scorecards said about one written version: every grading, with each question's score, evidence and suggestion. */
function GradingNotes({ improvement, gradings }: { improvement: ImprovementDetailOut; gradings: VersionEvaluation[] }) {
  const cards = new Map(improvement.scorecards.map((c) => [c.scorecard_revision_id, c.name]));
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
                  <Inline justify="between" align="baseline">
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

/** The sentence on how the best stands against the starting version, once the server has compared them. */
function outcomeSentence(improvement: ImprovementDetailOut, best: VersionOut, own: VersionOut): string | null {
  if (best.score === null || own.score === null) return null;
  const gap = Math.round(best.score) - Math.round(own.score);
  const points = plural(Math.abs(gap), "point");
  switch (improvement.outcome) {
    case "better":
      return `It scores ${points} above your version (${wholeScore(own.score)}). That is more than two judgings of the same content differ by, so the difference is real.`;
    case "within_noise":
      return `It scores ${points} above your version (${wholeScore(own.score)}), but two judgings of the same content differ by as much. Treat the two as equal.`;
    case "not_better":
      return "None of the new versions scored above your version.";
    case null:
      return null;
  }
}

/** The screen: the improvement as its kind shows it. */
export function ImprovementScreen() {
  const { project: projectId = "", improvement: id = "" } = useAddressParams();
  const live = useProjectEvents(projectId);
  const query = useQuery({
    queryKey: keys.improvement(projectId, id),
    queryFn: () => api.improvement(projectId, id),
    // Without the live stream, ask again while AI works, so versions appear as they are judged.
    refetchInterval: (q) => (!live && q.state.data?.ai?.job && isActive(q.state.data.ai.job.state) ? 3000 : false),
  });
  if (query.isPending) {
    return (
      // Printed, a You revise improvement is its review sheet alone (Page.css).
      <Page print="sheet">
        <Loading label="Loading the improvement" />
      </Page>
    );
  }
  // A refresh that fails for a moment keeps what the founder is reading, with a notice beside it. A failure that
  // says the improvement is gone or out of reach replaces it.
  if (!query.data || (query.error && !transientReadFailure(query.error))) {
    return (
      <Page>
        <ErrorState
          title="The improvement could not be loaded"
          error={query.error}
          onRetry={() => void query.refetch()}
          action={
            <Link href={improveHref(projectId)} icon="back">
              All improvements
            </Link>
          }
        />
      </Page>
    );
  }
  const o = query.data;
  const judgedWith = o.scorecards.map((c) => c.name).join(", ");
  return (
    <Page print="sheet">
      <ScreenHeader
        title={o.name}
        label="Improvement"
        trail={[{ label: "Improve", href: improveHref(projectId) }]}
        explain={o.goal || undefined}
      >
        {KIND_LABEL[o.mode]}
        {o.ai ? ` · ${o.ai.format_name}` : ""}
        {judgedWith ? ` · judged with ${judgedWith}` : ""} · started {formatDateTime(o.created_at)}
      </ScreenHeader>
      <RefreshNotice query={query} />
      {o.ai ? <AiView projectId={projectId} o={o} /> : <HumanView projectId={projectId} o={o} />}
    </Page>
  );
}

/**
 * The team's decision: which version they chose and why. Recorded once; another teammate's decision saved first
 * is shown instead of this one.
 */
function DecisionForm({
  projectId,
  o,
  choices,
  initial,
}: {
  projectId: string;
  o: ImprovementDetailOut;
  choices: { id: string; label: string }[];
  initial: string;
}) {
  const cache = useQueryClient();
  const [chosen, setChosen] = useState(initial);
  const [note, setNote] = useState("");
  // Settled either way: a refusal because a teammate decided first also refreshes to show their decision.
  const decide = useMutation({
    mutationFn: () => api.decideImprovement(projectId, o.id, { version_id: chosen, note: note.trim() }),
    onSettled: () =>
      Promise.all([
        cache.invalidateQueries({ queryKey: keys.improvement(projectId, o.id) }),
        cache.invalidateQueries({ queryKey: keys.improvements(projectId) }),
      ]),
  });
  return (
    <Section title="Decision">
      <Panel>
        <Form
          onSubmit={(e) => {
            e.preventDefault();
            if (!decide.isPending) decide.mutate();
          }}
        >
          <Select
            label="Which version do you keep?"
            value={chosen}
            options={choices}
            onChange={(v) => setChosen(String(v))}
          />
          <TextArea
            label="What did you decide, and why?"
            value={note}
            onChange={setNote}
            isRequired
            maxLength={NOTE_MAX}
          />
          {decide.isError && <ErrorState title="The decision could not be saved" error={decide.error} />}
          <Inline>
            <Button type="submit" variant="pri" isDisabled={!note.trim() || !chosen} isPending={decide.isPending}>
              Save decision
            </Button>
          </Inline>
        </Form>
      </Panel>
    </Section>
  );
}

/** The decision once recorded, with the version it chose. */
function Decided({ o, label }: { o: ImprovementDetailOut; label: string }) {
  if (!o.decision) return null;
  return (
    <Section title="Decision">
      <Panel>
        <Stack gap="xs">
          <Text weight="semibold">Kept: {label}</Text>
          <Text as="p">{o.decision.note}</Text>
        </Stack>
      </Panel>
    </Section>
  );
}

// ---------------------------------------------------------------------------- You revise

/** A scored page in the version list: the page, when it was scored, and the score. */
function versionName(v: VersionOut, mode: ImprovementDetailOut["mode"]): string {
  return `${originOf(v, mode)} · ${v.label} · ${formatDateTime(v.created_at)}`;
}

function HumanView({ projectId, o }: { projectId: string; o: ImprovementDetailOut }) {
  const starting = o.versions.find((v) => v.origin === "starting");
  const later = o.versions.filter((v) => v.origin !== "starting");
  const [selected, setSelected] = useState("");
  // The version on the review sheet: the decided one, else the one chosen here, else the best.
  const shown = o.decision?.version_id ?? (selected || o.best_version_id || later[0]?.id || "");
  // A new version is scored with the starting version's scorecard, since only scores of the same card compare.
  const run = useQuery({
    queryKey: keys.scoreRun(projectId, o.starting_version_id ?? ""),
    queryFn: () => api.scoreRun(projectId, o.starting_version_id ?? ""),
    enabled: Boolean(o.starting_version_id),
  });
  const input = run.data?.scoring_input;
  const document = input?.kind === "document";
  const url = input?.kind === "web" ? input.url : null;
  const card = run.data?.evaluation_summaries[0];
  const context = { url, improvement: o.url_segment ?? o.id, document };
  const scoreNew = card
    ? scorecardTabHref(projectId, card.url_segment ?? card.scorecard_revision_id, "score", context)
    : `${scoringHref(projectId)}?${new URLSearchParams({ improvement: o.id }).toString()}`;
  const runHref = (v: VersionOut) => `${scoreRunHref(projectId, v.id)}?improvement=${encodeURIComponent(o.id)}`;
  return (
    <>
      <Section
        title="Versions"
        count={o.versions.length}
        note="Change the page, then score it again with the same scorecard. Each new score is a new version, best first."
        actions={
          !o.decision &&
          !run.isPending && (
            <Link button="sec" size="sm" href={scoreNew}>
              {document ? "Score a new version of the document" : "Score a new version"}
            </Link>
          )
        }
      >
        <Panel padding="none">
          <Rows as="ul" aria-label="Versions">
            {[...(starting ? [starting] : []), ...later].map((v) => (
              <li key={v.id}>
                <Inline justify="between" align="start">
                  <Stack gap="2xs" align="start">
                    <Link href={runHref(v)} iconEnd="forward">
                      {originOf(v, o.mode)}
                    </Link>
                    <Text size="sm" tone="muted">
                      {v.label} · {formatDateTime(v.created_at)}
                      {v.id === o.best_version_id ? " · Best" : ""}
                    </Text>
                  </Stack>
                  <ScoreLine version={v} />
                </Inline>
              </li>
            ))}
          </Rows>
        </Panel>
      </Section>
      {later.length === 0 ? (
        <Panel padding="sm">
          <Text>No new version yet. Change the page, then score it again to see whether the change helped.</Text>
        </Panel>
      ) : (
        <>
          {!o.decision && later.length > 1 && (
            <Select
              label="Compare with the starting version"
              value={shown}
              options={later.map((v) => ({ id: v.id, label: versionName(v, o.mode) }))}
              onChange={(v) => setSelected(String(v))}
            />
          )}
          {/* The chosen version beside the starting one: the view's featured surface, read before deciding. */}
          {o.starting_version_id && shown && (
            <RevisionReview
              project={projectId}
              baseline={o.starting_version_id}
              revision={shown}
              decision={o.decision?.note}
            />
          )}
          {o.decision ? (
            <Decided
              o={o}
              label={versionName(later.find((v) => v.id === o.decision?.version_id) ?? later[0], o.mode)}
            />
          ) : (
            <DecisionForm
              key={shown}
              projectId={projectId}
              o={o}
              initial={shown}
              choices={later.map((v) => ({ id: v.id, label: versionName(v, o.mode) }))}
            />
          )}
        </>
      )}
    </>
  );
}

// ---------------------------------------------------------------------------- AI writes

function AiView({ projectId, o }: { projectId: string; o: ImprovementDetailOut }) {
  const navigate = useNavigate();
  const [replaceDraft, setReplaceDraft] = useState(false);
  const ai = o.ai;
  if (!ai) return null;
  const job = ai.job;
  const working = job !== null && isActive(job.state);
  const best = o.versions.find((v) => v.id === o.best_version_id);
  const own = o.versions.find((v) => v.id === o.starting_version_id);

  // The same format, goal and scorecards again, starting from the best there is: the next lap of the same work.
  const again = () => {
    if (!best?.content) return;
    const draft: Draft = {
      ...freshDraft(),
      mode: "ai",
      source: "again",
      format_name: ai.format_name,
      rows: toEditable(o.fields),
      checked: o.fields,
      name: o.name,
      goal: o.goal,
      own: true,
      starting: best.content,
      scorecard_revision_ids: o.scorecards.map((c) => c.scorecard_revision_id),
      size: ai.size,
    };
    try {
      sessionStorage.setItem(draftKey(projectId), JSON.stringify(draft));
    } catch {
      // Without storage the wizard simply opens empty.
    }
    setReplaceDraft(false);
    void navigate(improveWizardHref(projectId, "goal"));
  };

  const bestIsOwn = best !== undefined && best.id === own?.id;
  const heading = bestIsOwn
    ? "Your version scored highest"
    : ai.final_check_completed
      ? "Best version"
      : working
        ? "Best so far"
        : "Best version, not confirmed";
  const judged = o.versions.filter((v) => v.score !== null);
  const label = (v: VersionOut) => `${firstWords(o.fields, v.content ?? {}) || "Version"} · ${originOf(v, o.mode)}`;
  const kept = o.versions.find((v) => v.id === o.decision?.version_id);
  return (
    <>
      {working && job && (
        <JobProgress
          job={job}
          title="Writing new versions"
          barLabel="Writing progress"
          queuedStage="The improvement is in the queue."
          note="It takes a few minutes. You can leave this page; the result will be here when you come back."
        />
      )}
      {job?.state === "failed" && (
        <Panel padding="sm">
          <Text role="alert">
            {job.error || "The work stopped before it finished."} Only the judging that was done was charged.
          </Text>
        </Panel>
      )}
      {best?.content && (
        <Panel featured padding="lg">
          <Stack>
            <Inline justify="between" align="start">
              <Stack gap="2xs">
                <Heading level={2}>{heading}</Heading>
                <ScoreLine version={best} />
              </Stack>
              <CopyText text={() => contentText(o.fields, best.content ?? {})} label="Copy" />
            </Inline>
            <ContentView fields={o.fields} content={best.content} lead />
            {!bestIsOwn && best.label && <Text tone="muted">What it tries: {best.label}</Text>}
            {own && o.outcome && <Text>{outcomeSentence(o, best, own)}</Text>}
            {!ai.final_check_completed && !working && (
              <Text tone="muted">
                The final check did not finish, so this rests on one judging. A single score can flatter a version.
              </Text>
            )}
            {!working && (
              <Inline>
                <Button onPress={() => (loadDraft(projectId).mode ? setReplaceDraft(true) : again())}>
                  Improve again from this one
                </Button>
              </Inline>
            )}
          </Stack>
        </Panel>
      )}
      {best && (
        <Section title="What the scorecards said about it">
          <Panel>
            <GradingNotes improvement={o} gradings={best.gradings} />
          </Panel>
        </Section>
      )}
      {!working &&
        judged.length > 0 &&
        (o.decision ? (
          <Decided o={o} label={kept ? label(kept) : "A version no longer listed"} />
        ) : (
          <DecisionForm
            projectId={projectId}
            o={o}
            initial={best?.id ?? judged[0].id}
            choices={judged.map((v) => ({ id: v.id, label: label(v) }))}
          />
        ))}
      {o.versions.length > 0 && (
        <Section title="Every version" count={o.versions.length} note="Best first. The best few were judged twice.">
          <Panel padding="none">
            <Rows>
              {o.versions.map((v, at) => {
                const words = firstWords(o.fields, v.content ?? {}) || "Version";
                return (
                  <li key={v.id}>
                    <Stack gap="xs">
                      <Inline justify="between" align="start">
                        <Stack gap="2xs">
                          <Text weight="semibold">
                            {at + 1}. {words}
                          </Text>
                          <Text size="sm" tone="muted">
                            {originOf(v, o.mode)}
                            {v.origin !== "starting" && v.label ? ` · ${v.label}` : ""}
                            {v.id === o.best_version_id ? " · Best" : ""}
                          </Text>
                        </Stack>
                        <ScoreLine version={v} />
                      </Inline>
                      <Disclosure title={`Version ${at + 1} in full, with the scorecards' notes`} look="link">
                        <Stack>
                          <ContentView fields={o.fields} content={v.content ?? {}} />
                          <GradingNotes improvement={o} gradings={v.gradings} />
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
          title="Replace your improvement draft?"
          confirmLabel="Replace draft"
          onConfirm={again}
        >
          <Text>This project has an unfinished improvement. Replacing its draft starts from this result.</Text>
        </ConfirmDialog>
      )}
    </>
  );
}
