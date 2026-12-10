/**
 * Next up: the one thing that most needs the founder, as the page's featured card with its one primary action,
 * and the next few as a short list. The order comes from overview.ts; this file says each item in words.
 */
import type { ReactNode } from "react";
import { ItemList, Item } from "@/general/frontend/ui/collections/ItemList";
import { Link } from "@/general/frontend/ui/controls/Link";
import { formatDate } from "@/general/frontend/ui/display/format";
import { ScoreMark } from "@/general/frontend/ui/display/Measures";
import { scoreRange, wholeScore } from "@/general/frontend/ui/display/scoreFormat";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { ScoreRuler } from "@/general/frontend/ui/paper/ScoreRuler";
import { improvementHref } from "@/improvements/frontend/links";
import { personaHref } from "@/personas/frontend/links";
import { scoreRunHref, scorecardWizardHref, scoringHref } from "@/scorecards/frontend/links";
import { scoreAgainHref } from "./addresses";
import { pageLabel, type ScorecardScore, type NextItem } from "./overview";
import { ChangeNote } from "./ScoreMarks";

/** How many items follow the featured one. Anything further is left to its own screen. */
const QUEUE = 3;

/** One item in words: what it is, why it matters, and the action that deals with it. */
interface Told {
  key: string;
  title: string;
  detail: string;
  action: string;
  href: string;
}

function tell(project: string, item: NextItem): Told {
  switch (item.kind) {
    // Work in progress: nothing to do but watch, so it leads and the page does not ask for anything else first.
    case "scoring":
      return {
        key: `scoring ${item.run.id}`,
        title: `Scoring ${pageLabel(item.run)} now`,
        detail: "The Judge is scoring this input. Results appear here when the run finishes.",
        action: "Watch progress",
        href: scoreRunHref(project, item.run.url_segment ?? item.run.id),
      };
    case "writing":
      return {
        key: `writing ${item.improvement.id}`,
        title: `Writing new versions of ${item.improvement.name}`,
        detail: item.job.stage || "New versions are being written and judged against your scorecards.",
        action: "Watch progress",
        href: improvementHref(project, item.improvement.url_segment ?? item.improvement.id),
      };
    // An open You revise improvement: a decision once the page has a new version, and that new version before.
    case "decide":
      return {
        key: `decide ${item.improvement.id}`,
        title: `Keep the changes to ${pageLabel(item.starting)}?`,
        detail: `“${item.improvement.name}”: the page has been scored again since you started. Compare the two versions and record what you decide.`,
        action: "Compare the versions",
        href: improvementHref(project, item.improvement.url_segment ?? item.improvement.id),
      };
    case "rescore":
      return {
        key: `rescore ${item.improvement.id}`,
        title: item.starting ? `Score ${pageLabel(item.starting)} again` : `Pick up “${item.improvement.name}”`,
        detail: `“${item.improvement.name}” is waiting for a score of the changed page, to compare with its starting version.`,
        action: "Score a new version",
        href: improvementHref(project, item.improvement.url_segment ?? item.improvement.id),
      };
    // Scores: the lowest one to work on, then a page whose last run gave no score at all.
    case "weakest": {
      const { latest, scorecard } = item.tile;
      return {
        key: `weakest ${scorecard.scorecard_id}`,
        title: `${scorecard.name} scored ${wholeScore(latest.score)} on ${pageLabel(latest.run)}`,
        detail: "It is your lowest latest score. The scorecard says which questions cost the most and what to change.",
        action: "See what to fix",
        href: scoreRunHref(project, latest.run.url_segment ?? latest.run.id),
      };
    }
    case "failed":
      return {
        key: `failed ${item.run.id}`,
        title: `${pageLabel(item.run)} could not be scored`,
        detail: item.run.job.error ?? "Its last run failed before the Judge could grade it.",
        action: "Score it again",
        href: scoreAgainHref(project, item.run),
      };
    // A persona to research, then a researched persona without a scorecard.
    case "research":
      return {
        key: `research ${item.persona.id}`,
        title: `Research ${item.persona.name}`,
        detail:
          "Research finds what this persona cares about, with sources, so a scorecard built from them is grounded.",
        action: "Open the persona",
        href: personaHref(project, item.persona.url_segment ?? item.persona.id),
      };
    case "scorecard":
      return {
        key: `scorecard ${item.persona.id}`,
        title: `Build a scorecard for ${item.persona.name}`,
        detail: "They are researched but grade nothing yet. A scorecard turns what they care about into questions.",
        action: "Build a scorecard",
        href: scorecardWizardHref(project, "start", item.persona.id),
      };
  }
}

/** One side of an improvement's decision: the score as it was, or as it is now, with its range and the day it was scored. */
function Side({ label, entry }: { label: string; entry: ScorecardScore }) {
  // The headline mark stands alone on its line, so two sides fit a phone; the range joins the date beneath it.
  const range = entry.low !== null && entry.high !== null ? `${scoreRange(entry.low, entry.high)} · ` : "";
  return (
    <Stack gap="2xs" role="group" aria-label={label} className="overview-side">
      <Text size="sm" weight="semibold" tone="muted">
        {label}
      </Text>
      <ScoreMark score={entry.score} size="xl" confidence={entry.summary.agreement?.level} />
      <Text size="sm" tone="muted">
        {`${range}${formatDate(entry.run.created_at)}`}
      </Text>
    </Stack>
  );
}

function single(run: ScorecardScore["run"]): ScorecardScore | null {
  const summary = run.evaluation_summaries[0];
  return summary?.score === null || summary === undefined
    ? null
    : { run, summary, score: summary.score, low: summary.low, high: summary.high };
}

/** An improvement's starting and latest scores side by side and on one ruler, with the change between them. */
function Decision({ item }: { item: Extract<NextItem, { kind: "decide" }> }) {
  const before = single(item.starting);
  const after = single(item.latest);
  if (!before || !after) return null;
  return (
    <Stack gap="sm" className="overview-decision">
      <Inline gap="lg" align="start">
        <Side label="Before" entry={before} />
        <Side label="After" entry={after} />
      </Inline>
      <ScoreRuler
        score={after.score}
        low={after.low}
        high={after.high}
        line={after.run.passing_score}
        previous={{ score: before.score, low: before.low, high: before.high }}
        scale
      />
      <ChangeNote before={before} after={after} />
    </Stack>
  );
}

/** The featured card: a headline, one sentence, the page's primary action, and for a decision its two scores. */
function Featured({
  title,
  detail,
  action,
  aside,
}: {
  title: string;
  detail: string;
  /** The page's one primary button. */
  action: ReactNode;
  /** A decision's two scores, beside the words on a wide page and under them on a narrow one. */
  aside?: ReactNode;
}) {
  return (
    <Panel featured padding="lg" className="overview-next">
      <Stack gap="md" className="overview-next-words">
        <Stack gap="xs">
          <Heading level={3} size="xl">
            {title}
          </Heading>
          <Text as="p" tone="muted">
            {detail}
          </Text>
        </Stack>
        <Inline>{action}</Inline>
      </Stack>
      {aside}
    </Panel>
  );
}

export function NextUp({ project, items }: { project: string; items: NextItem[] }) {
  const [first, ...rest] = items;
  if (!first) {
    return (
      <Section title="Next up">
        <Featured
          title="You're up to date"
          detail="Nothing is waiting on you. Changed a page since its last score? Score it again to see what moved."
          action={
            <Link button="pri" href={scoringHref(project)} iconEnd="forward">
              Score a page
            </Link>
          }
        />
      </Section>
    );
  }
  // The first item is the featured card with the page's primary button; the queue's actions are secondary.
  const told = tell(project, first);
  const queue = rest.slice(0, QUEUE).map((item) => tell(project, item));
  return (
    <>
      <Section title="Next up">
        <Featured
          title={told.title}
          detail={told.detail}
          action={
            <Link button="pri" href={told.href} iconEnd="forward">
              {told.action}
            </Link>
          }
          aside={first.kind === "decide" ? <Decision item={first} /> : undefined}
        />
      </Section>
      {queue.length > 0 && (
        <Section title="After that">
          <ItemList>
            {queue.map((item) => (
              <Item
                key={item.key}
                title={item.title}
                meta={item.detail}
                actions={
                  <Link button="sec" size="sm" href={item.href} aria-label={`${item.action}: ${item.title}`}>
                    {item.action}
                  </Link>
                }
              />
            ))}
          </ItemList>
        </Section>
      )}
    </>
  );
}
