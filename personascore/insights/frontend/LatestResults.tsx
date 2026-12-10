/**
 * Latest results: the same latest scores seen three ways, by scorecard (Scores), by persona (Panel) and by page
 * or document (Pages). The switch sits on the section's heading, beside what it changes, and the browser
 * remembers the choice as it does Grid and List.
 */
import { useQueries } from "@tanstack/react-query";
import type { Key } from "react-aria-components";
import { api, keys } from "@/general/frontend/backend_api/client";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Segmented, ToggleButton } from "@/general/frontend/ui/controls/ToggleButton";
import { useStoredChoice } from "@/general/frontend/ui/controls/ViewSwitch";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { formatDate } from "@/general/frontend/ui/display/format";
import { isActive } from "@/general/frontend/ui/display/JobProgress";
import { Grid, Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Empty } from "@/general/frontend/ui/layout/States";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { MarginNote } from "@/general/frontend/ui/paper/Marks";
import { ScoreRuler } from "@/general/frontend/ui/paper/ScoreRuler";
import { personaHref } from "@/personas/frontend/links";
import { PersonaFace } from "@/personas/frontend/PersonaFace";
import { jobStateMark } from "@/scorecards/frontend/format";
import { scoreRunHref, scorecardHref, scorecardWizardHref } from "@/scorecards/frontend/links";
import { RunCover } from "@/scorecards/frontend/RunCover";
import { ScorecardAvatar } from "@/scorecards/frontend/ScorecardAvatar";
import { scoreAgainHref, scoreWithHref } from "./addresses";
import { pageLabel, type CardScore, type Overview, type PageTile, type PanelTile, type ScoreTile } from "./overview";
import { ChangeNote, ScoreFigure } from "./ScoreMarks";

const LENSES = ["scores", "panel", "pages"] as const;
type Lens = (typeof LENSES)[number];

/** Where and when a score was given: "acme.example/pricing · 9 Mar 2026". */
function Where({ entry }: { entry: CardScore }) {
  return (
    <Text size="sm" tone="muted" className="overview-where">
      {`${pageLabel(entry.run)} · ${formatDate(entry.run.created_at)}`}
    </Text>
  );
}

/** A score on its ruler against the run's passing line, with the previous score of the same page behind it. */
function Ruler({ latest, previous }: { latest: CardScore; previous: CardScore | null }) {
  return (
    <ScoreRuler
      score={latest.score}
      low={latest.low}
      high={latest.high}
      line={latest.run.passing_score}
      previous={previous ? { score: previous.score, low: previous.low, high: previous.high } : undefined}
    />
  );
}

function ScoresLens({ project, tiles }: { project: string; tiles: ScoreTile[] }) {
  if (tiles.length === 0) {
    return (
      <Empty
        title="No scorecards yet"
        action={
          <Link button="sec" href={scorecardWizardHref(project)} icon="plus">
            Build a scorecard
          </Link>
        }
      >
        Each scorecard appears here with its latest score.
      </Empty>
    );
  }
  return (
    <Grid as="ul" min="md" className="overview-tiles">
      {tiles.map(({ card, latest, previous }) => (
        <Panel as="li" key={card.id} padding="md" lift className="overview-tile">
          <Stack gap="sm">
            <Inline gap="sm" wrap={false}>
              <ScorecardAvatar card={card} size="thumb" />
              <Heading level={3} size="md">
                <Link href={scorecardHref(project, card.url_segment ?? card.id)}>{card.name}</Link>
              </Heading>
            </Inline>
            {latest ? (
              <>
                <Inline gap="sm" justify="between">
                  <ScoreFigure entry={latest} size="lg" />
                  {previous && <ChangeNote before={previous} after={latest} />}
                </Inline>
                <Ruler latest={latest} previous={previous} />
                <Where entry={latest} />
              </>
            ) : (
              <>
                <Text size="sm" tone="muted">
                  Not scored yet
                </Text>
                <Inline>
                  <Link
                    href={scoreWithHref(project, card)}
                    iconEnd="forward"
                    aria-label={`Score a page with ${card.name}`}
                  >
                    Score a page
                  </Link>
                </Inline>
              </>
            )}
          </Stack>
        </Panel>
      ))}
    </Grid>
  );
}

/** What a persona's tile says when it has no score to show, and the one link that would change that. */
function PanelGap({ project, tile }: { project: string; tile: PanelTile }) {
  const { persona, scores } = tile;
  const href = personaHref(project, persona.url_segment ?? persona.id);
  if (!persona.researched_at) {
    return (
      <>
        <Text size="sm" tone="muted">
          Not researched yet
        </Text>
        <Inline>
          <Link href={href} iconEnd="forward" aria-label={`Research ${persona.name}`}>
            Research
          </Link>
        </Inline>
      </>
    );
  }
  if (scores.length === 0) {
    return (
      <>
        <Text size="sm" tone="muted">
          No scorecard built from them yet
        </Text>
        <Inline>
          <Link
            href={scorecardWizardHref(project, "start", persona.id)}
            icon="plus"
            aria-label={`Build a scorecard for ${persona.name}`}
          >
            Build a scorecard
          </Link>
        </Inline>
      </>
    );
  }
  return null;
}

function PanelLens({ project, tiles }: { project: string; tiles: PanelTile[] }) {
  // Each persona's finding is the weakest question of their lowest score, which only the run's own page carries.
  // One read per persona with a score; the reads share the run screen's cache.
  const runs = [...new Set(tiles.flatMap((tile) => (tile.weakest?.latest ? [tile.weakest.latest.run.id] : [])))];
  const details = useQueries({
    queries: runs.map((run) => ({ queryKey: keys.scoreRun(project, run), queryFn: () => api.scoreRun(project, run) })),
  });
  if (tiles.length === 0) {
    return (
      <Empty title="No personas yet">
        Each persona appears here with the scores of the scorecards built from them.
      </Empty>
    );
  }
  return (
    <Grid as="ul" min="md" className="overview-tiles">
      {tiles.map((tile) => {
        const { persona, scores, weakest } = tile;
        // The lowest-scoring question of that run, once its page has been read; until then the tile shows scores only.
        const detail = weakest?.latest ? details[runs.indexOf(weakest.latest.run.id)]?.data : undefined;
        const evaluation = detail?.evaluations.find((found) => found.card_id === weakest?.latest?.card.card_id);
        const finding = evaluation?.criteria.reduce<(typeof evaluation.criteria)[number] | null>(
          (low, criterion) => (low && low.score <= criterion.score ? low : criterion),
          null,
        );
        return (
          <Panel as="li" key={persona.id} padding="md" lift className="overview-tile">
            <Stack gap="sm">
              <Inline gap="sm" wrap={false}>
                <PersonaFace subject={persona} size="thumb" />
                <Stack gap="none">
                  <Heading level={3} size="md">
                    <Link href={personaHref(project, persona.url_segment ?? persona.id)}>{persona.name}</Link>
                  </Heading>
                  {persona.segment && (
                    <Text size="sm" tone="muted">
                      {persona.segment}
                    </Text>
                  )}
                </Stack>
              </Inline>
              {scores.map(({ card, latest }) => (
                <Inline key={card.id} gap="sm" justify="between" className="overview-row">
                  <Text size="sm">{card.name}</Text>
                  {latest ? (
                    <ScoreFigure entry={latest} />
                  ) : (
                    <Link
                      href={scoreWithHref(project, card)}
                      iconEnd="forward"
                      aria-label={`Score a page with ${card.name}`}
                    >
                      Score a page
                    </Link>
                  )}
                </Inline>
              ))}
              {finding && (
                <MarginNote label={finding.question} tone="pen">
                  {finding.improvement}
                </MarginNote>
              )}
              <PanelGap project={project} tile={tile} />
            </Stack>
          </Panel>
        );
      })}
    </Grid>
  );
}

/** One tile per page or document: its cover, when it was last scored, and each card's score on it. */
function PagesLens({ project, tiles }: { project: string; tiles: PageTile[] }) {
  return (
    <Grid as="ul" min="md" className="overview-tiles">
      {tiles.map((page) => {
        // The tile opens the page's latest finished score, or its newest run when none has finished.
        const shown = page.scores[0]?.latest.run ?? page.run;
        const state = page.run.job.state;
        return (
          <Panel as="li" key={page.key} padding="md" lift className="overview-tile">
            <Stack gap="sm">
              <Inline gap="sm" wrap={false} align="start">
                {shown.has_cover && <RunCover project={project} run={shown.id} />}
                <Stack gap="2xs" className="overview-page-name">
                  <Heading level={3} size="md">
                    <Link href={scoreRunHref(project, shown.url_segment ?? shown.id)}>{page.name}</Link>
                  </Heading>
                  <Inline gap="xs">
                    <Text size="sm" tone="muted">
                      {`${page.document ? "Document" : "Web page"} · ${formatDate(page.run.created_at)}`}
                    </Text>
                    {state !== "done" && (
                      <StatusMark tone={jobStateMark(state).tone}>{jobStateMark(state).label}</StatusMark>
                    )}
                  </Inline>
                </Stack>
              </Inline>
              {page.scores.map(({ latest, previous }) => (
                <Inline key={latest.card.lineage} gap="sm" justify="between" className="overview-row">
                  <Text size="sm">{latest.card.name}</Text>
                  <Inline gap="sm">
                    {previous && <ChangeNote before={previous} after={latest} />}
                    <ScoreFigure entry={latest} />
                  </Inline>
                </Inline>
              ))}
              {!isActive(state) && (
                <Inline>
                  <Link
                    href={scoreAgainHref(project, shown)}
                    iconEnd="forward" // The name starts with the words drawn, so someone speaking to their device can say what they see.
                    aria-label={`Score again: ${page.name}`}
                  >
                    Score again
                  </Link>
                </Inline>
              )}
            </Stack>
          </Panel>
        );
      })}
    </Grid>
  );
}

export function LatestResults({ project, overview }: { project: string; overview: Overview }) {
  const [lens, setLens] = useStoredChoice<Lens>("personascore-overview-lens", LENSES, "scores");
  return (
    <Section
      title="Latest results"
      actions={
        <Segmented
          aria-label="Show results by"
          value={lens}
          // The group never allows an empty choice, so the key is always one of the lenses.
          onChange={(key: Key | null) => setLens(LENSES.find((choice) => choice === key) ?? "scores")}
        >
          <ToggleButton id="scores">Scores</ToggleButton>
          <ToggleButton id="panel">Panel</ToggleButton>
          <ToggleButton id="pages">Pages</ToggleButton>
        </Segmented>
      }
    >
      {lens === "scores" && <ScoresLens project={project} tiles={overview.scores} />}
      {lens === "panel" && <PanelLens project={project} tiles={overview.panel} />}
      {lens === "pages" && <PagesLens project={project} tiles={overview.pages} />}
    </Section>
  );
}
