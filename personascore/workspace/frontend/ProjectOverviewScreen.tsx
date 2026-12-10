/**
 * A project's overview (`/p/:project`), where a project opens: what the product is, and what to do next. Each
 * next step links to its screen and reflects the corresponding project resources.
 */
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { PersonaChip } from "@/general/frontend/ui/display/Chips";
import { useQuery } from "@tanstack/react-query";
import { transientReadFailure, api, keys } from "@/general/frontend/backend_api/client";
import { useProjectEvents } from "@/general/frontend/backend_api/live";
import type { ScorecardRunOut } from "@/general/frontend/backend_api/types";
import { Link } from "@/general/frontend/ui/controls/Link";
import { StatusMark, type StatusTone } from "@/general/frontend/ui/display/Chips";
import { plural } from "@/general/frontend/ui/display/format";
import { Inline, Spacer, Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Rows, Panel } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { RefreshNotice, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { Fact, Facts, Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { projectSectionHref } from "./links";
import "./ProjectOverviewScreen.css";

/** One of the things a project does next: what it is, where it is done, and how far it has got. */
interface NextStep {
  title: string;
  detail: string;
  /** The screen where the step is done; left out for a step whose module is not built yet. */
  href?: string;
  /** How far the step has got, as a word and a tone; left out while that is not known (loading, or it failed). */
  status?: { label: string; tone: StatusTone };
}

const NOT_STARTED = { label: "Not started", tone: "neutral" } as const;

/** The project's name, product and brief, then the panel and next-steps checklist. */
export function ProjectOverviewScreen() {
  // The route always has `:project`; the default only satisfies the type.
  const { project: projectId = "" } = useAddressParams();
  // Changes made elsewhere (another tab, a teammate) arrive over the project's event stream and refetch this query.
  const live = useProjectEvents(projectId);
  const query = useQuery({
    queryKey: keys.project(projectId),
    queryFn: () => api.project(projectId),
    // While the stream is not working, check now and then instead, so the page does not go quietly out of date.
    refetchInterval: live ? false : 30_000,
  });

  // How far the next steps have got. The lists belong to other modules' screens; the overview only counts them,
  // through the same keys those screens use, so the event stream refreshes the counts along with the screens. A
  // failure of either is not reported here: its step simply shows no status, and its own screen says why.
  const personas = useQuery({
    queryKey: keys.personas(projectId),
    queryFn: () => api.personas(projectId),
    refetchInterval: live ? false : 30_000,
  });
  const runs = useQuery({
    queryKey: keys.scoreRuns(projectId),
    queryFn: () => api.scoreRuns(projectId),
    refetchInterval: live ? false : 30_000,
  });

  if (query.isPending) {
    return (
      <Page>
        <ScreenHeader title="Project" />
        <Loading layout="detail" label="Loading project" />
      </Page>
    );
  }
  if (!query.data || (query.error && !transientReadFailure(query.error))) {
    return (
      <Page>
        <ErrorState title="This project could not be opened" error={query.error} onRetry={() => void query.refetch()} />
      </Page>
    );
  }
  const project = query.data;
  const { url, brief } = project.product;
  const researched = personas.data?.filter((p) => p.researched_at).length;
  const steps: NextStep[] = [
    {
      title: "Add personas",
      detail: "Describe the people the product is for: their role, where they work and what they care about.",
      href: projectSectionHref(projectId, "personas"),
      status: personas.data && personasStatus(personas.data.length),
    },
    {
      title: "Research",
      detail: "Open a persona to research their role, pains and objections and review the cited evidence.",
      href: projectSectionHref(projectId, "personas"),
      status:
        researched === undefined
          ? undefined
          : researched
            ? { label: `${researched} researched`, tone: "holds" }
            : NOT_STARTED,
    },
    {
      title: "Score your site",
      detail: "Every persona grades the page a visitor lands on, with what to improve.",
      href: projectSectionHref(projectId, "scorecards"),
      status: runs.data && scoringStatus(runs.data),
    },
  ];

  return (
    <Page>
      <RefreshNotice query={query} />
      <ScreenHeader label="Project" title={project.name} />

      <Section title="Product">
        <Panel padding="lg">
          <Stack gap="sm">
            <Facts layout="side">
              <Fact label="Website">
                {url === null ? (
                  <Text tone="muted">Not set</Text>
                ) : /^https?:\/\//i.test(url) ? (
                  // A new tab, so following the product's address does not close the app; noreferrer keeps the
                  // project's address from being sent to that site.
                  <Link href={url} target="_blank" rel="noreferrer" iconEnd="external">
                    {url}
                    <span className="visually-hidden">, opens in a new tab</span>
                  </Link>
                ) : (
                  // Linked only when it is a web address: any other scheme a person typed is shown, never followed.
                  url
                )}
              </Fact>
            </Facts>
            {brief ? (
              <Text as="p" className="project-brief">
                {brief}
              </Text>
            ) : (
              <Text as="p" tone="muted">
                No brief yet.
              </Text>
            )}
          </Stack>
        </Panel>
      </Section>

      {personas.data && (
        <Section
          title={personas.data.length ? "Your panel" : "Who’s deciding whether to buy?"}
          actions={
            <Link button="pri" href={projectSectionHref(projectId, personas.data.length ? "scorecards" : "personas")}>
              {personas.data.length ? "Score a page" : "Build your panel"}
            </Link>
          }
        >
          <Panel padding="lg">
            {personas.data.length ? (
              <Inline>
                {personas.data.map((p) => (
                  <Link key={p.id} href={projectSectionHref(projectId, "personas") + "/" + encodeURIComponent(p.id)}>
                    <PersonaChip character={p.character} name={p.name} color={p.persona_color} />
                  </Link>
                ))}
              </Inline>
            ) : (
              <Text>Start with the people who evaluate, buy, and use your product.</Text>
            )}
          </Panel>
        </Section>
      )}
      <Section title="Next steps" note="What turns this project into researched personas and a scored site.">
        <Panel padding="none">
          <Rows as="ol">
            {steps.map((step) => (
              <Inline as="li" key={step.title} gap="sm" align="start" wrap={false}>
                {/* align="start": the title's link is as wide as its words, not as the row. */}
                <Stack gap="2xs" align="start">
                  {step.href ? (
                    <Link href={step.href} iconEnd="forward">
                      <Text weight="semibold">{step.title}</Text>
                    </Link>
                  ) : (
                    <Text weight="semibold">{step.title}</Text>
                  )}
                  <Text tone="muted" size="sm">
                    {step.detail}
                  </Text>
                </Stack>
                <Spacer />
                {step.status && <StatusMark tone={step.status.tone}>{step.status.label}</StatusMark>}
              </Inline>
            ))}
          </Rows>
        </Panel>
      </Section>
    </Page>
  );
}

/** "Add personas": done as soon as there is one, and says how many. */
function personasStatus(count: number): NextStep["status"] {
  return count > 0 ? { label: `${count.toLocaleString("en-US")} added`, tone: "holds" } : NOT_STARTED;
}

/**
 * "Score your site": counts the runs that finished, since a run that failed scored nothing. With none finished
 * but one under way it says so, so a run just started does not read as "Not started".
 */
function scoringStatus(runs: readonly ScorecardRunOut[]): NextStep["status"] {
  const scored = runs.filter((run) => run.job.state === "done").length;
  if (scored > 0) return { label: scored === 1 ? "Scored once" : `Scored ${plural(scored, "time")}`, tone: "holds" };
  const underWay = runs.some((run) => run.job.state === "queued" || run.job.state === "running");
  return underWay ? { label: "Scoring now", tone: "open" } : NOT_STARTED;
}
