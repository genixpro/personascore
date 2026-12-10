/**
 * A project's overview (`/p/:project`), where a project opens: the one thing that needs the founder next, then
 * the latest scores by scorecard, persona or page. Until the project has a score it shows the steps to one
 * instead. docs/design/project-overview.md says what it does and why.
 */
import { useQuery } from "@tanstack/react-query";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import { useProjectEvents } from "@/general/frontend/backend_api/live";
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Section } from "@/general/frontend/ui/layout/Section";
import { ErrorState, Loading, RefreshNotice } from "@/general/frontend/ui/layout/States";
import { Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { pageName } from "@/scorecards/frontend/format";
import { FirstScore } from "./FirstScore";
import { LatestResults } from "./LatestResults";
import { NextUp } from "./NextUp";
import { overviewOf } from "./overview";
import "./ProjectOverviewScreen.css";

/** The product's address under the project's name: a link only when it is a web address. */
function Website({ url }: { url: string }) {
  if (!/^https?:\/\//i.test(url)) return <Text tone="muted">{url}</Text>;
  return (
    // A new tab, so following the product's address does not close the app; noreferrer keeps the project's
    // address from being sent to that site.
    <Link href={url} target="_blank" rel="noreferrer" iconEnd="external">
      {pageName(url)}
      <span className="visually-hidden">, opens in a new tab</span>
    </Link>
  );
}

export function ProjectOverviewScreen() {
  // The route always has `:project`; the default only satisfies the type.
  const { project: projectId = "" } = useAddressParams();
  // Changes made elsewhere (another tab, a teammate, a finished run) arrive over the project's event stream and
  // refetch these queries. While the stream is not working, check now and then instead.
  const live = useProjectEvents(projectId);
  const refetchInterval = live ? (false as const) : 30_000;
  const project = useQuery({
    queryKey: keys.project(projectId),
    queryFn: () => api.project(projectId),
    refetchInterval,
  });
  // The lists belong to other modules' screens. The overview reads them through the same keys those screens use,
  // so one visit fills the cache for the next and the event stream refreshes both.
  const personas = useQuery({
    queryKey: keys.personas(projectId),
    queryFn: () => api.personas(projectId),
    refetchInterval,
  });
  const scorecards = useQuery({
    queryKey: keys.scorecards(projectId),
    queryFn: () => api.scorecards(projectId),
    refetchInterval,
  });
  const runs = useQuery({
    queryKey: keys.scoreRuns(projectId),
    queryFn: () => api.scoreRuns(projectId),
    refetchInterval,
  });
  const loops = useQuery({
    queryKey: keys.improvementLoops(projectId),
    queryFn: () => api.improvementLoops(projectId),
    refetchInterval,
  });
  const optimizations = useQuery({
    queryKey: keys.optimizations(projectId),
    queryFn: () => api.optimizations(projectId),
    refetchInterval,
  });

  if (project.isPending) {
    return (
      <Page>
        <ScreenHeader title="Project" />
        <Loading layout="detail" label="Loading project" />
      </Page>
    );
  }
  if (!project.data || (project.error && !transientReadFailure(project.error))) {
    return (
      <Page>
        <ErrorState
          title="This project could not be opened"
          error={project.error}
          onRetry={() => void project.refetch()}
        />
      </Page>
    );
  }
  const { name, product } = project.data;
  // The page is nothing without these three. A failed refresh keeps what was read; a failed first read is said.
  const needed = [personas, scorecards, runs];
  const failed = needed.filter((read) => read.isError && (!read.data || !transientReadFailure(read.error)));
  // Loops and optimizations only add to Next up, so their failure removes those entries and nothing else; Improve
  // reports it. The page waits for them to answer, so Next up does not change under the reader.
  const settled = !loops.isPending && !optimizations.isPending;
  const overview =
    personas.data && scorecards.data && runs.data && settled
      ? overviewOf({
          personas: personas.data,
          scorecards: scorecards.data,
          runs: runs.data,
          loops: loops.data ?? [],
          optimizations: optimizations.data ?? [],
        })
      : null;

  return (
    <Page>
      <RefreshNotice query={project} />
      <ScreenHeader label="Project" title={name}>
        {product.url && <Website url={product.url} />}
      </ScreenHeader>
      {needed.map((read, i) => (
        // The three reads keep their order, so the index names each one.
        // oxlint-disable-next-line react/no-array-index-key
        <RefreshNotice key={i} query={read} />
      ))}
      {failed.length > 0 ? (
        <ErrorState
          title="The project's results could not be loaded"
          error={failed[0].error}
          onRetry={() => failed.forEach((read) => void read.refetch())}
        />
      ) : !overview || !personas.data || !scorecards.data ? (
        <Loading layout="detail" label="Loading the project's results" />
      ) : overview.scored ? (
        <>
          <NextUp project={projectId} items={overview.next} />
          <LatestResults project={projectId} overview={overview} />
        </>
      ) : (
        <FirstScore project={projectId} overview={overview} personas={personas.data} scorecards={scorecards.data} />
      )}
      {product.description && (
        <Section title="Product" card>
          <Text as="p" className="project-product-description">
            {product.description}
          </Text>
        </Section>
      )}
    </Page>
  );
}
