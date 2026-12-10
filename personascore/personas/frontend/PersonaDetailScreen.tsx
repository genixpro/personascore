/**
 * One persona (`/p/:project/personas/:persona`): who they are, and what research found about people in their
 * role. Research is a web search for what such people say (their pains, what makes them look for a product, their
 * objections), started from here and taking about a minute. While a run works the screen shows what it is doing,
 * updating live; when it fails, why; when it is done, the findings with their sources. The page is the persona's
 * profile (profile/PersonaProfile.tsx, docs/design/persona-page.md); this screen supplies its actions and banner.
 * Research is priced first: the button asks for a quote and the run starts only once that quote is confirmed
 * (QuotedAction.tsx).
 */
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { useSearchParams } from "react-router";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import { useProjectEvents } from "@/general/frontend/backend_api/live";
import type { PersonaDetailOut, ResearchModule } from "@/general/frontend/backend_api/types";
import { QuotedAction } from "@/general/frontend/billing/QuotedAction";
import { IconLink } from "@/general/frontend/ui/controls/IconButton";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { isActive, JobProgress } from "@/general/frontend/ui/display/JobProgress";
import { Inline } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { PersonaLoading } from "./PersonaLoading";
import { Empty, RefreshNotice, ErrorState } from "@/general/frontend/ui/layout/States";
import { Text } from "@/general/frontend/ui/layout/Text";
import { researchStatus, researchSummary } from "./format";
import { sharingHref, personasHref } from "./links";
import { PersonaCharacterRequest } from "./PersonaCharacterRequest";
import { PersonaProfile } from "./profile/PersonaProfile";
import { RESEARCH_SETTINGS_TAB, ResearchSettingsTab } from "./profile/ResearchSettingsTab";
import { newScorecardHref, ScorecardsTab } from "./profile/ScorecardsTab";

/** Loads the persona and keeps it current, then hands it to PersonaView. */
export function PersonaDetailScreen() {
  // The route always has both; the defaults only satisfy the type, and an empty id would be refused by the API.
  const { project: projectId = "", persona: personaId = "" } = useAddressParams();
  // A research run's progress and its findings arrive over the project's event stream, which marks this query
  // stale (liveEvents.ts: the "personas" and "jobs" topics both reach a persona).
  const live = useProjectEvents(projectId);
  const query = useQuery({
    queryKey: keys.persona(projectId, personaId),
    queryFn: () => api.persona(projectId, personaId),
    // While the stream is not working, ask every few seconds for as long as research is under way, so the progress
    // keeps moving and the findings appear. Otherwise the persona only changes when someone acts on it.
    refetchInterval: (q) => {
      const job = q.state.data?.research_job;
      const characterJob = q.state.data?.character_job;
      return !live && ((job && isActive(job.state)) || (characterJob && isActive(characterJob.state))) ? 3000 : false;
    },
  });

  if (query.isPending) return <PersonaLoading />;
  if (!query.data || (query.error && !transientReadFailure(query.error))) {
    return (
      <Page>
        {/* A persona that was removed will not come back on a retry: the way out is the list. The header keeps the
            screen's title, as in every other state. */}
        <ScreenHeader title="Persona" />
        <ErrorState
          title="This persona could not be opened"
          error={query.error}
          onRetry={() => void query.refetch()}
          action={
            <Link href={personasHref(projectId)} icon="back">
              All personas
            </Link>
          }
        />
      </Page>
    );
  }
  return (
    <>
      <PersonaView projectId={projectId} persona={query.data} />
      <RefreshNotice query={query} />
    </>
  );
}

/** The persona's profile, with the project page's actions, job banner and Scorecards tab. */
function PersonaView({ projectId, persona }: { projectId: string; persona: PersonaDetailOut }) {
  // Only for the browser tab's title; the same query the overview uses, so it is usually cached, and its failure
  // costs the title one part.
  const project = useQuery({ queryKey: keys.project(projectId), queryFn: () => api.project(projectId) });
  const research = useResearch(projectId, persona);
  const status = researchStatus(persona);

  return (
    <Page>
      <PersonaProfile
        subject={persona}
        label="Persona"
        context={project.data?.name}
        status={
          // Where the research stands, and when it was done and what it found.
          <Inline gap="sm">
            <StatusMark tone={status.tone}>{status.label}</StatusMark>
            {persona.research && (
              <Text size="sm" tone="muted">
                {researchSummary(persona.research)}
              </Text>
            )}
          </Inline>
        }
        trail={[{ label: "Personas", href: personasHref(projectId) }]}
        secondary={
          <>
            {!research.primary && research.button}
            {/* A persona can have many scorecards: a new one here, and the rest on their own tab. */}
            <Link button="sec" href={newScorecardHref(projectId, persona.id)}>
              New scorecard
            </Link>
            <IconLink framed glyph="share" label="Share" href={sharingHref(projectId, persona.id)} />
          </>
        }
        primary={research.primary && research.button}
        banner={
          <>
            <PersonaCharacterRequest persona={persona} />
            {research.banner}
          </>
        }
        empty={research.empty}
        extraTabs={[
          {
            ...RESEARCH_SETTINGS_TAB,
            content: research.settings,
          },
          {
            id: "scorecards",
            label: "Scorecards",
            content: <ScorecardsTab project={projectId} persona={persona.id} />,
          },
        ]}
      />
    </Page>
  );
}

/**
 * The persona's research controls: the one button that prices and starts a run, the banner for a run that is
 * working or has failed, and the explanation shown while there is no research.
 * The newest run and the research the persona has are separate things: a run that is working or has failed is
 * shown above the findings of an earlier one, which stay until a new run replaces them.
 */
function useResearch(
  projectId: string,
  persona: PersonaDetailOut,
): { button: ReactNode; primary: boolean; banner: ReactNode; empty: ReactNode; settings: ReactNode } {
  const queryClient = useQueryClient();
  const [params] = useSearchParams();
  const editingModules = params.get("tab") === RESEARCH_SETTINGS_TAB.id;
  const { research, research_job: job } = persona;
  const active = job !== null && isActive(job.state);

  const start = useMutation({
    mutationFn: ({ quote, sections }: { quote: string; sections?: ResearchModule[] }) =>
      api.startResearch(projectId, persona.id, quote, sections && { research_modules: sections }),
    onSuccess: (started, { sections }) => {
      // Show the new run at once, so the progress replaces the button's "Starting…" without waiting for the
      // refetch below.
      queryClient.setQueryData<PersonaDetailOut>(
        keys.persona(projectId, persona.id),
        (shown) => shown && { ...shown, research_modules: sections ?? shown.research_modules, research_job: started },
      );
    },
    // Asked again after a refusal too: "already being researched" means the screen was out of date, and "not
    // found" that the persona is gone. The list's key is the prefix of this persona's, so both are refreshed.
    onSettled: () => void queryClient.invalidateQueries({ queryKey: keys.personas(projectId) }),
  });

  // One place in every state: the quote, then its confirmation (QuotedAction.tsx, which also reports a refusal),
  // while no run is working; a disabled button while one is, so a second run cannot be started over the first.
  // Research is the page's main task until it has run, and again whenever a new price can be asked for; while the
  // research settings tab is open, saving them is. The header places the button by this, so it is never a second
  // primary action.
  const running = active || (start.isPending && start.variables.sections !== undefined);
  const primary = !editingModules && !(running && research !== null);
  const button = running ? (
    <Button variant={primary ? "pri" : "sec"} isDisabled>
      {research ? "Research again" : "Research this persona"}
    </Button>
  ) : (
    <QuotedAction
      key={persona.id}
      project={projectId}
      request={{ pricing_target: { kind: "persona_research", persona_id: persona.id } }}
      label="Get research price"
      variant={primary ? "pri" : "sec"}
      onConfirm={async (id) => {
        await start.mutateAsync({ quote: id });
      }}
    />
  );

  const banner = (
    <>
      {job && active && (
        <JobProgress
          job={job}
          level={3}
          title="Research in progress"
          barLabel="Research progress"
          queuedStage="The research is in the queue."
          note="It takes about a minute. You can leave this page: the research carries on, and what it finds will be here."
        />
      )}
      {job?.state === "failed" && (
        // An alert: a run that fails while the person watches should be announced, not only drawn.
        <ErrorState title="The research did not finish">
          {job.error ?? "The research failed."} {research ? "The findings below are from an earlier run. " : ""}
          Use the research button to try again.
        </ErrorState>
      )}
    </>
  );

  // Nothing found yet. While the first run works, its progress says so; the explanation is for a persona nobody
  // has researched, or whose only run failed.
  const empty = !active && (
    <Empty title="Not researched yet">
      Research searches the web for what people in this role say about their work: what gets in their way, what makes
      them look for a product, and why they might say no. It takes about a minute, and every finding names the pages it
      rests on.
    </Empty>
  );

  const settings = (
    <ResearchSettingsTab
      key={`${persona.id}/${persona.research_modules.join(",")}`}
      project={projectId}
      persona={persona.id}
      saved={persona.research_modules}
      active={active}
      saving={start.isPending}
      onSave={async (quote, sections) => {
        await start.mutateAsync({ quote, sections });
      }}
    />
  );

  return { button, primary, banner, empty, settings };
}
