/**
 * Scoring's landing page (`/p/:project/scorecards`): every scorecard a page can be judged by, as a grid of cards or
 * a list of rows, each with its avatar and latest score, and the project's runs still in progress beneath them. Opening a card is where it is used: its
 * questions, scoring a page with it and its history (ScorecardScreen). **New scorecard** opens the wizard.
 *
 * A card's avatar is the icon it is recognised by (ScorecardAvatar.tsx). A card with none asks for one when it is
 * first listed here, and the list is read more often while any is being drawn, so it appears without a reload.
 *
 * Scoring used to open on a form with a choice of card; it now opens on the cards themselves (user decision,
 * 2026-12-09). An address and an improvement loop that arrive here (`?url=`, `?loop=`, from Improve or an old
 * `/scores` link) ride along to the chosen card's Score tab.
 */
import { useAddressSegment, useAddressParams } from "@/general/frontend/navigation/addresses";
import { useQuery } from "@tanstack/react-query";
import { useId } from "react";
import { useSearchParams } from "react-router";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import { useProjectEvents } from "@/general/frontend/backend_api/live";
import type { CardListing } from "@/general/frontend/backend_api/types";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Checkbox } from "@/general/frontend/ui/forms/fields";
import { Link } from "@/general/frontend/ui/controls/Link";
import { useStoredView, ViewSwitch } from "@/general/frontend/ui/controls/ViewSwitch";
import { formatDate } from "@/general/frontend/ui/display/format";
import { isActive } from "@/general/frontend/ui/display/JobProgress";
import { Grid, Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel, Rows } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Empty, ErrorState, RefreshNotice, Loading } from "@/general/frontend/ui/layout/States";
import { Fig, Heading, Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { ScorecardSources } from "./ScorecardSources";
import { scoreWithRange, wholeScore } from "./format";
import { scorecardHref, scorecardTabHref, scorecardWizardHref, scoreRunHref, scoringHref } from "./links";
import { ScorePageForm } from "./ScorecardScoreTab";
import { RunsTable } from "./RunsTable";
import { ScorecardAvatar, useAvatarRequests } from "./ScorecardAvatar";
import "./ScorecardsScreen.css";

/** Where the browser remembers Grid or List for this screen. */
const VIEW_KEY = "personascore-scorecards-view";

/** "5 questions · version 2": what a card asks and how often it has changed. */
function cardFacts(questions: number, version: number): string {
  return `${questions} ${questions === 1 ? "question" : "questions"} · version ${version}`;
}

/** The scorecards, the Grid · List switch, the way to make a new card, and the runs under way. */
export function ScorecardsScreen() {
  const { project = "" } = useAddressParams();
  const projectSegment = useAddressSegment("project", project);
  const [params, setParams] = useSearchParams();
  const live = useProjectEvents(project);
  const cards = useQuery({
    queryKey: keys.scorecards(project),
    queryFn: () => api.scorecards(project),
    // Without the stream, ask every few seconds while an avatar is being drawn, and now and then otherwise.
    refetchInterval: (query) => {
      if (live) return false;
      return query.state.data?.some((card) => card.avatar_job && isActive(card.avatar_job.state)) ? 3000 : 30_000;
    },
  });
  // A transient refresh keeps both the list and the panel draft. A missing or inaccessible card list
  // cannot supply names or choices to the panel form.
  const available = cards.error && !transientReadFailure(cards.error) ? undefined : cards.data;
  const panel = params.get("panel") === "1";
  const selection = [...new Set(params.getAll("card"))].filter((id) => available?.some((card) => card.id === id));
  useAvatarRequests(project, available);
  const info = useQuery({ queryKey: keys.project(project), queryFn: () => api.project(project) });
  const [view, setView] = useStoredView(VIEW_KEY);
  // A page and a loop sent here are passed on to whichever card scores it.
  const context = { url: params.get("url"), loop: params.get("loop") };
  const scoreHref = (card: CardListing) =>
    scorecardTabHref(projectSegment, card.url_segment ?? card.id, "score", context);
  // The header's is the screen's one primary action; the empty state repeats it as a secondary beside its
  // explanation, so the two never compete (docs/design/visual-system.md).
  const create = (variant: "pri" | "sec") => (
    <Link button={variant} href={scorecardWizardHref(project)}>
      New scorecard
    </Link>
  );
  return (
    <Page>
      <ScreenHeader
        title="Scoring"
        explain="Score a page with one card, or run a panel of cards on the same capture."
        context={info.data?.name}
        view={<ViewSwitch view={view} onChange={setView} />}
        secondary={
          <>
            {(available?.length ?? 0) >= 2 && (
              <Button
                onPress={() => {
                  // Keep a selection in the location so a checkout return can restore it.
                  const next = new URLSearchParams(params);
                  if (panel) {
                    next.delete("panel");
                    next.delete("card");
                  } else next.set("panel", "1");
                  setParams(next);
                }}
              >
                {panel ? "Close panel setup" : "Run a panel"}
              </Button>
            )}
            {/* Starting the run becomes the primary action when panel setup is open, so New scorecard steps down. */}
            {panel && create("sec")}
          </>
        }
        primary={!panel && create("pri")}
      />
      {panel && available && available.length >= 2 && (
        <ScorePageForm
          project={project}
          scorecardIds={selection}
          minimum={2}
          returnTo={scoringHref(project) + "?" + params.toString()}
          website={context.url ?? info.data?.product.url ?? null}
        >
          <Stack role="group" aria-labelledby="panel-cards-label">
            <Text id="panel-cards-label" weight="semibold">
              Choose 2 to 20 scorecards
            </Text>
            <Stack gap="xs">
              {available.map((card) => (
                <Checkbox
                  key={card.id}
                  isSelected={selection.includes(card.id)}
                  isDisabled={selection.length >= 20 && !selection.includes(card.id)}
                  onChange={(checked) => {
                    // Append choices in selection order so the published result follows the same order.
                    const next = new URLSearchParams(params);
                    if (checked) next.append("card", card.id);
                    else next.delete("card", card.id);
                    setParams(next, { replace: true });
                  }}
                >
                  {card.name} · version {card.version}
                </Checkbox>
              ))}
            </Stack>
          </Stack>
        </ScorePageForm>
      )}
      {available && <RefreshNotice query={cards} />}
      {cards.isPending ? (
        <Loading layout={view} label="Loading scorecards" cover="square" />
      ) : !available ? (
        <ErrorState title="Scorecards could not be loaded" error={cards.error} onRetry={() => void cards.refetch()} />
      ) : available.length === 0 ? (
        <Empty title="No scorecards yet" action={create("sec")}>
          Create a scorecard with or without a persona or committee as its source.
        </Empty>
      ) : view === "list" ? (
        <Panel padding="none">
          <Rows as="ul" aria-label="Scorecards" data-view="list">
            {available.map((card) => (
              <li key={card.lineage} className="scorecard-row">
                <ScorecardAvatar card={card} size="thumb" />
                <Stack gap="2xs" align="start" className="scorecard-row-text">
                  <Link href={scorecardHref(projectSegment, card.url_segment ?? card.id)}>
                    <Text weight="semibold">{card.name}</Text>
                  </Link>
                  <ScorecardSources {...card} />
                </Stack>
                <LastScore project={project} card={card} />
                <Text tone="muted" size="sm">
                  {cardFacts(card.criteria_count, card.version)}
                </Text>
                <Link button="sec" size="sm" href={scoreHref(card)} aria-label={`Score a page with ${card.name}`}>
                  Score a page
                </Link>
              </li>
            ))}
          </Rows>
        </Panel>
      ) : (
        <Grid as="ul" aria-label="Scorecards" data-view="grid" className="scorecard-grid">
          {available.map((card) => (
            <ScorecardTile
              key={card.lineage}
              card={card}
              href={
                context.url || context.loop
                  ? scoreHref(card)
                  : scorecardHref(projectSegment, card.url_segment ?? card.id)
              }
            />
          ))}
        </Grid>
      )}
      <RunsInProgress project={project} />
    </Page>
  );
}

/** The grid tile is one link. Its gauge describes the latest run without creating a second tab stop. */
function ScorecardTile({ card, href }: { card: CardListing; href: string }) {
  const descriptionId = useId();
  const score = card.last_score ? wholeScore(card.last_score.score) : null;
  const arc = "M 6 34 A 17 17 0 1 1 34 34";
  return (
    <Panel as="li" padding="none" lift className="scorecard-card">
      <Link href={href} className="scorecard-card-link" aria-describedby={descriptionId}>
        <ScorecardAvatar card={card} size="cover" />
        <div className="scorecard-card-body">
          <Heading level={2} size="lg">
            {card.name}
          </Heading>
          <span className="scorecard-gauge" aria-hidden="true" data-empty={score === null || undefined}>
            <svg viewBox="0 0 40 40" fill="none" focusable="false">
              <path className="scorecard-gauge-track" d={arc} />
              {/* Use the displayed integer for both the arc and the number. A zero leaves the track empty. */}
              {score !== null && Number(score) > 0 && (
                <path className="scorecard-gauge-fill" d={arc} pathLength="100" strokeDasharray={`${score} 100`} />
              )}
            </svg>
            <Fig>{score ?? "—"}</Fig>
          </span>
        </div>
        <span id={descriptionId} hidden>
          {score === null ? "Not scored yet" : `Last score ${score} out of 100`}
        </span>
      </Link>
    </Panel>
  );
}

/**
 * The card's most recent score, with its range and date, linking to that run's result; or that it has none yet.
 * The score is whichever revision of the card was graded last, so an edit does not hide it.
 */
function LastScore({ project, card }: { project: string; card: CardListing }) {
  const last = card.last_score;
  if (!last)
    return (
      <Text size="sm" tone="faint">
        Not scored yet
      </Text>
    );
  const value = scoreWithRange(last.score, last.low, last.high);
  return (
    <Text size="sm">
      Last score {/* Named with the card, since every card in the list has a link like it. */}
      <Link href={scoreRunHref(project, last.run_id)} aria-label={`Last score of ${card.name}: ${value}`}>
        <Fig>{value}</Fig>
      </Link>{" "}
      <Text as="span" tone="muted">
        · {formatDate(last.scored_at)}
      </Text>
    </Text>
  );
}

/** The project's unfinished runs, whichever card they use, so work a founder left can be resumed from here. */
function RunsInProgress({ project }: { project: string }) {
  const live = useProjectEvents(project);
  const runs = useQuery({
    queryKey: keys.scoreRuns(project),
    queryFn: () => api.scoreRuns(project),
    // Without the stream, ask every few seconds while a run is under way, and now and then otherwise.
    refetchInterval: (query) => {
      if (live) return false;
      return query.state.data?.some((run) => isActive(run.job.state)) ? 3000 : 30_000;
    },
  });
  const latest = runs.data?.slice(0, 10) ?? [];
  if (runs.isError && (!runs.data || !transientReadFailure(runs.error)))
    return (
      <Section title="Scoring runs">
        <ErrorState title="Scores could not be loaded" error={runs.error} onRetry={() => void runs.refetch()} />
      </Section>
    );
  if (runs.isPending) return <Loading compact label="Loading recent scoring runs" />;
  if (latest.length === 0) return <RefreshNotice query={runs} />;
  return (
    <Section title="Scoring runs">
      <RefreshNotice query={runs} />
      <RunsTable projectId={project} runs={latest} />
    </Section>
  );
}
