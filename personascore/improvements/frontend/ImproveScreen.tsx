/**
 * Improve (`/p/:project/improve`, docs/design/improve.md): every improvement in the project as one list, whoever
 * makes its new versions. The dashed item that leads the list starts another (the kit's AddTile, as on Personas
 * and Scoring); the wizard's first step asks who will make the new versions.
 *
 * Each row says what kind it is (You revise or AI writes), its starting score and its best so far, and where it
 * stands in words. Improvements still open come first; those the team has decided on follow.
 *
 * The old address of one improvement loop (`?loop=`) opens that improvement, and a score sent to start one
 * (`?baseline=`) opens the wizard with it chosen.
 */
import { useQuery } from "@tanstack/react-query";
import { Navigate, useSearchParams } from "react-router";
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import { useProjectEvents } from "@/general/frontend/backend_api/live";
import type { ImprovementOut } from "@/general/frontend/backend_api/types";
import { AddTile } from "@/general/frontend/ui/controls/AddTile";
import { Link } from "@/general/frontend/ui/controls/Link";
import { StatusMark, type StatusTone } from "@/general/frontend/ui/display/Chips";
import { plural } from "@/general/frontend/ui/display/format";
import { isActive } from "@/general/frontend/ui/display/JobProgress";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel, Rows } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Empty, ErrorState, Loading, RefreshNotice } from "@/general/frontend/ui/layout/States";
import { Fig, Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { wholeScore } from "@/scorecards/frontend/format";
import { improveWizardHref, improvementHref } from "./links";

/** Who makes an improvement's new versions, in the words the app uses everywhere. */
export const KIND_LABEL = { human: "You revise", ai: "AI writes" } as const;

/** How far an AI improvement has got, in words: the round it is on, the final check, or how it ended. */
export function progressOf(ai: NonNullable<ImprovementOut["ai"]>): string {
  const state = ai.job?.state ?? "done";
  if (state === "queued") return "Waiting to start";
  if (state === "failed") return ai.rounds_done ? `Stopped after round ${ai.rounds_done}` : "Stopped";
  if (state === "done") return ai.final_check_completed ? "Best confirmed" : "Finished";
  return ai.rounds_done >= ai.rounds ? "Final check" : `Round ${ai.rounds_done + 1} of ${ai.rounds}`;
}

/** Where an improvement stands, as a status word with its tone. */
export function standing(item: ImprovementOut): { label: string; tone: StatusTone } {
  if (item.decision) return { label: "Decided", tone: "holds" };
  if (item.ai) {
    const state = item.ai.job?.state ?? "done";
    if (state === "failed") return { label: progressOf(item.ai), tone: "not-hold" };
    if (state === "done") return { label: `${progressOf(item.ai)} · ready to decide`, tone: "open" };
    return { label: progressOf(item.ai), tone: "open" };
  }
  if (item.version_count === 0) return { label: "Waiting for a new version", tone: "neutral" };
  return { label: `${plural(item.version_count, "new version")} · ready to decide`, tone: "open" };
}

/** "54 → 71": the starting score and the best later one, each only once there is one. */
function ScoreChange({ item }: { item: ImprovementOut }) {
  const from = item.starting_score;
  const to = item.best_score;
  if (from === null && to === null) return <Text tone="faint">No score yet</Text>;
  return (
    <Inline gap="xs">
      {from !== null && <Fig>{wholeScore(from)}</Fig>}
      {from !== null && to !== null && (
        <>
          <span aria-hidden="true">→</span>
          <span className="visually-hidden">to </span>
        </>
      )}
      {to !== null && <Fig weight="semibold">{wholeScore(to)}</Fig>}
    </Inline>
  );
}

function ImprovementRow({ project, item }: { project: string; item: ImprovementOut }) {
  const state = standing(item);
  return (
    <li>
      <Inline justify="between">
        <Stack gap="2xs" align="start">
          <Link href={improvementHref(project, item.url_segment ?? item.id)}>
            <Text weight="semibold">{item.name}</Text>
          </Link>
          <Text size="sm" tone="muted">
            {KIND_LABEL[item.mode]}
            {item.ai ? ` · ${item.ai.format_name}` : ""}
            {item.scorecards.length ? ` · ${item.scorecards.map((c) => c.name).join(", ")}` : ""}
          </Text>
        </Stack>
        <Inline gap="md">
          <ScoreChange item={item} />
          <StatusMark tone={state.tone}>{state.label}</StatusMark>
        </Inline>
      </Inline>
    </li>
  );
}

/** The screen. */
export function ImproveScreen() {
  const { project = "" } = useAddressParams();
  const [params] = useSearchParams();
  const live = useProjectEvents(project);
  const query = useQuery({
    queryKey: keys.improvements(project),
    queryFn: () => api.improvements(project),
    // Without the live stream, a list with AI work under way asks again so its scores and states keep up.
    refetchInterval: (q) =>
      !live && q.state.data?.some((item) => item.ai?.job && isActive(item.ai.job.state)) ? 5000 : false,
  });
  const loop = params.get("loop");
  if (loop) return <Navigate to={improvementHref(project, loop)} replace />;
  const baseline = params.get("baseline");
  if (baseline) return <Navigate to={improveWizardHref(project, "goal", baseline)} replace />;

  const found = query.data ?? [];
  const open = found.filter((item) => !item.decision);
  const decided = found.filter((item) => item.decision);
  // A refresh that fails for a moment keeps the list it was refreshing; any other failure replaces it.
  const failed = query.isError && (!query.data || !transientReadFailure(query.error));
  return (
    <Page>
      <ScreenHeader
        title="Improve"
        explain="Make a page or a piece of content score better. You revise it, or AI writes new versions; either way every version is scored, and you see whether a change really helped."
      />
      <RefreshNotice query={query} />
      {query.isPending ? (
        <Loading label="Loading improvements" />
      ) : failed ? (
        <ErrorState
          title="The improvements could not be loaded"
          error={query.error}
          onRetry={() => void query.refetch()}
        />
      ) : found.length === 0 ? (
        // With nothing listed there is nothing for the dashed item to lead, so the empty state offers the wizard.
        <Empty
          title="Nothing improved yet"
          action={
            <Link button="pri" href={improveWizardHref(project)}>
              Start an improvement
            </Link>
          }
        >
          Revise a page yourself and score each new version, or let AI write versions of a hero, an ad or pricing and
          improve on the best. Either way you see whether a change really helped.
        </Empty>
      ) : (
        <>
          <Section title="In progress" count={open.length}>
            <Panel padding="none">
              <Rows as="ul" aria-label="Improvements in progress" data-view="list">
                <AddTile view="list" href={improveWizardHref(project)}>
                  Start an improvement
                </AddTile>
                {open.map((item) => (
                  <ImprovementRow key={item.id} project={project} item={item} />
                ))}
              </Rows>
            </Panel>
          </Section>
          {decided.length > 0 && (
            <Section title="Decided" count={decided.length}>
              <Panel padding="none">
                <Rows as="ul" aria-label="Decided improvements">
                  {decided.map((item) => (
                    <ImprovementRow key={item.id} project={project} item={item} />
                  ))}
                </Rows>
              </Panel>
            </Section>
          )}
        </>
      )}
    </Page>
  );
}
