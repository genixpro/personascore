/**
 * Scoring's landing page (`/p/:project/scorecards`): every scorecard a page can be judged by, as a grid of cards or
 * a list of rows, each with its avatar and latest score. Opening a card is where it is used: its questions, scoring
 * a page with it and its history (ScorecardScreen). **New scorecard** opens the wizard.
 *
 * A new scorecard starts from the dashed item that leads the cards (the kit's AddTile), as on Personas, not from a
 * header button, and the cards use the grid's narrow cell, about a third smaller than before (user decision,
 * 2026-12-10).
 *
 * The page lists the cards alone. The project's scoring runs were listed beneath them until the user removed the
 * list as not relevant here (2026-12-10); a card's runs are on its Score and History tabs.
 *
 * A card's avatar is the icon it is recognised by (ScorecardAvatar.tsx). A card with none asks for one when it is
 * first listed here, and the list is read more often while any is being drawn, so it appears without a reload.
 *
 * Scoring used to open on a form with a choice of card; it now opens on the cards themselves (user decision,
 * 2026-12-09). An address and an improvement that arrive here (`?url=`, `?improvement=`, from Improve or an old
 * `/scores` link) ride along to the chosen card's Score tab.
 */
import { ScoreMark } from "@/general/frontend/ui/display/Measures";
import { LastScore, agreementLabel } from "@/general/frontend/ui/screen/ScoreReading";
import { useAddressSegment, useAddressParams } from "@/general/frontend/navigation/addresses";
import { useQuery } from "@tanstack/react-query";
import { useId } from "react";
import { useSearchParams } from "react-router";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import { useProjectEvents } from "@/general/frontend/backend_api/live";
import type { CardListing } from "@/general/frontend/backend_api/types";
import { AddTile } from "@/general/frontend/ui/controls/AddTile";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Checkbox } from "@/general/frontend/ui/forms/fields";
import { Link } from "@/general/frontend/ui/controls/Link";
import { useStoredView, ViewSwitch } from "@/general/frontend/ui/controls/ViewSwitch";
import { isActive } from "@/general/frontend/ui/display/JobProgress";
import { Grid, Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel, Rows } from "@/general/frontend/ui/layout/Panel";
import { Empty, ErrorState, RefreshNotice, Loading } from "@/general/frontend/ui/layout/States";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { ScorecardSources } from "./ScorecardSources";
import { wholeScore } from "./format";
import { scorecardHref, scorecardTabHref, scorecardWizardHref, scoringHref } from "./links";
import { DocumentPicker } from "./DocumentPicker";
import { ScorePageForm } from "./ScorecardScoreTab";
import { ScorecardAvatar, useAvatarRequests } from "./ScorecardAvatar";
import "./ScorecardsScreen.css";

/** Where the browser remembers Grid or List for this screen. */
const VIEW_KEY = "personascore-scorecards-view";

/** "5 questions · revision 2": what a card asks and how often it has changed. */
function cardFacts(questions: number, version: number): string {
  return `${questions} ${questions === 1 ? "criterion" : "criteria"} · revision ${version}`;
}

/** The scorecards behind the dashed item that makes a new one, and the Grid · List switch. */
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
  const selection = [...new Set(params.getAll("card"))].filter((id) =>
    available?.some((card) => card.scorecard_revision_id === id),
  );
  useAvatarRequests(project, available);
  const info = useQuery({ queryKey: keys.project(project), queryFn: () => api.project(project) });
  const [view, setView] = useStoredView(VIEW_KEY);
  // A page and an improvement sent here are passed on to whichever card scores it.
  const context = { url: params.get("url"), improvement: params.get("improvement") };
  const scoreHref = (card: CardListing) =>
    scorecardTabHref(projectSegment, card.url_segment ?? card.scorecard_revision_id, "score", context);
  // The dashed item that leads the cards, in the shape of whichever view is showing.
  const add = (
    <AddTile view={view} href={scorecardWizardHref(project)}>
      New scorecard
    </AddTile>
  );
  return (
    <Page>
      <ScreenHeader
        title="Scoring"
        explain="Score a page with one card, or run a panel of cards on the same capture."
        context={info.data?.name}
        view={<ViewSwitch view={view} onChange={setView} />}
        secondary={
          (available?.length ?? 0) >= 2 && (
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
          )
        }
      />
      {params.get("upload") && (
        <DocumentPicker
          project={project}
          initial={params.get("upload")}
          reservation={params.get("upload")}
          onReady={ignoreReady}
        />
      )}
      {panel && available && available.length >= 2 && (
        <ScorePageForm
          project={project}
          scorecardIds={selection}
          minimum={2}
          returnTo={scoringHref(project) + "?" + params.toString()}
          website={info.data?.product.url ?? null}
        >
          <Stack role="group" aria-labelledby="panel-cards-label">
            <Text id="panel-cards-label" weight="semibold">
              Choose 2 to 20 scorecards
            </Text>
            <Stack gap="xs">
              {available.map((card) => (
                <Checkbox
                  key={card.scorecard_revision_id}
                  isSelected={selection.includes(card.scorecard_revision_id)}
                  isDisabled={selection.length >= 20 && !selection.includes(card.scorecard_revision_id)}
                  onChange={(checked) => {
                    // Append choices in selection order so the published result follows the same order.
                    const next = new URLSearchParams(params);
                    if (checked) next.append("card", card.scorecard_revision_id);
                    else next.delete("card", card.scorecard_revision_id);
                    setParams(next, { replace: true });
                  }}
                >
                  {card.name} · revision {card.revision_number}
                </Checkbox>
              ))}
            </Stack>
          </Stack>
        </ScorePageForm>
      )}
      {available && <RefreshNotice query={cards} />}
      {cards.isPending ? (
        <Loading layout={view} min="xs" label="Loading scorecards" cover="square" />
      ) : !available ? (
        <ErrorState title="Scorecards could not be loaded" error={cards.error} onRetry={() => void cards.refetch()} />
      ) : available.length === 0 ? (
        // With no cards there is nothing for the dashed item to lead, so the empty state offers the wizard itself.
        <Empty
          title="No scorecards yet"
          action={
            <Link button="pri" href={scorecardWizardHref(project)}>
              New scorecard
            </Link>
          }
        >
          Create a scorecard with or without a persona or committee as its source.
        </Empty>
      ) : view === "list" ? (
        <Panel padding="none">
          <Rows as="ul" aria-label="Scorecards" data-view="list">
            {add}
            {available.map((card) => (
              <li key={card.scorecard_id} className="scorecard-row">
                <ScorecardAvatar card={card} size="thumb" />
                <Stack gap="2xs" align="start" className="scorecard-row-text">
                  <Link href={scorecardHref(projectSegment, card.url_segment ?? card.scorecard_revision_id)}>
                    <Text weight="semibold">{card.name}</Text>
                  </Link>
                  <ScorecardSources {...card} />
                </Stack>
                <LastScore project={project} card={card} />
                <Text tone="muted" size="sm">
                  {cardFacts(card.criteria_count, card.revision_number)}
                </Text>
                <Link button="sec" size="sm" href={scoreHref(card)} aria-label={`Score a page with ${card.name}`}>
                  Score a page
                </Link>
              </li>
            ))}
          </Rows>
        </Panel>
      ) : (
        <Grid as="ul" min="xs" aria-label="Scorecards" data-view="grid" className="scorecard-grid">
          {add}
          {available.map((card) => (
            <ScorecardTile
              key={card.scorecard_id}
              card={card}
              href={
                context.url || context.improvement
                  ? scoreHref(card)
                  : scorecardHref(projectSegment, card.url_segment ?? card.scorecard_revision_id)
              }
            />
          ))}
        </Grid>
      )}
    </Page>
  );
}

/** The grid tile is one link. Its gauge describes the latest run without creating a second tab stop. */
function ScorecardTile({ card, href }: { card: CardListing; href: string }) {
  const descriptionId = useId();
  const score = card.last_score ? wholeScore(card.last_score.score) : null;
  return (
    <Panel as="li" padding="none" lift className="scorecard-card">
      <Link href={href} className="scorecard-card-link" aria-describedby={descriptionId}>
        <ScorecardAvatar card={card} size="cover" />
        <div className="scorecard-card-body">
          <Heading level={2} size="md">
            {card.name}
          </Heading>
          <span aria-hidden="true">
            {card.last_score ? (
              <ScoreMark score={card.last_score.score} confidence={card.last_score.agreement?.level} size="sm" />
            ) : (
              <Text size="sm" tone="muted">
                Not scored yet
              </Text>
            )}
          </span>
        </div>
        <span id={descriptionId} hidden>
          {score === null
            ? "Not scored yet"
            : `Last score ${score} out of 100${card.last_score?.agreement ? ", " + agreementLabel(card.last_score.agreement.level) : ""}`}
        </span>
      </Link>
    </Panel>
  );
}

/** The connected agent observes readiness through its status tool. */
function ignoreReady() {}
