/** Per-card scores and evidence from the run's shared capture. */
import { ScoreMark } from "@/general/frontend/ui/display/Measures";
import { ScoreFigure } from "@/general/frontend/ui/screen/ScoreReading";
import type { CriterionResultOut, RunCardOut, ScorecardEvaluationOut } from "@/general/frontend/backend_api/types";
import { Disclosure, DisclosureGroup } from "@/general/frontend/ui/collections/Disclosure";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Rows } from "@/general/frontend/ui/layout/Panel";
import { ErrorState } from "@/general/frontend/ui/layout/States";
import { Text } from "@/general/frontend/ui/layout/Text";
import { MarginNote, Stamp } from "@/general/frontend/ui/paper/Marks";
import { ScoreRuler } from "@/general/frontend/ui/paper/ScoreRuler";
import { SheetBox } from "@/general/frontend/ui/paper/Sheet";
import { OpenEvidenceButton, type EvidencePdf } from "./evidencePdf";
import { scoreRange } from "./format";
import { scorecardHref } from "./links";
import "./RunResults.css";

interface ResultsProps {
  project: string;
  evaluationSummaries: readonly RunCardOut[];
  evaluations: readonly ScorecardEvaluationOut[];
  passingScore?: number;
  pdf?: EvidencePdf;
}

/** A card's score: its persisted evaluation's score, which can arrive before the run's own summary of the card. */
function cardScore(card: RunCardOut, evaluations: readonly ScorecardEvaluationOut[]) {
  const evaluation = evaluations.find((item) => item.scorecard_revision_id === card.scorecard_revision_id);
  return { evaluation, score: evaluation?.score ?? card.score, error: card.error || evaluation?.error || null };
}

/**
 * The selected evaluations in order, including slots whose evaluations are still pending. One scorecard's criteria are
 * listed outright, under a sheet header that already names it, shows its score (`CardScoreBox`) and links the
 * revision used (`ScorecardUsed`); a panel's scorecards are rows that open.
 */
export function RunResults({ project, evaluationSummaries, evaluations, passingScore, pdf }: ResultsProps) {
  if (evaluationSummaries.length === 1) {
    return (
      <CardFindings card={evaluationSummaries[0]} evaluations={evaluations} passingScore={passingScore} pdf={pdf} />
    );
  }
  return (
    <DisclosureGroup allowsMultipleExpanded>
      <div className="verdict-list">
        {evaluationSummaries.map((card) => {
          const { score, error, evaluation } = cardScore(card, evaluations);
          return (
            <Disclosure
              key={card.scorecard_revision_id}
              id={card.scorecard_revision_id}
              heading={3}
              triggerClassName="verdict-trigger"
              panelClassName="verdict-findings"
              title={
                <Inline as="span" gap="md">
                  <Text weight="semibold">{card.name}</Text>
                  {score === null ? (
                    <Text tone="muted">{error ? "No score" : "Awaiting score"}</Text>
                  ) : (
                    <>
                      <ScoreMark
                        score={score}
                        size="md"
                        confidence={(evaluation?.agreement ?? card.agreement)?.level}
                      />
                      {passingScore === 50 && score < passingScore && <Stamp tone="blocker">Below 50</Stamp>}
                      {card.low !== null && card.high !== null && (
                        <Text tone="muted">Range {scoreRange(card.low, card.high)}</Text>
                      )}
                    </>
                  )}
                </Inline>
              }
            >
              <Stack gap="md">
                <ScorecardUsed project={project} card={card} />
                <CardFindings card={card} evaluations={evaluations} passingScore={passingScore} pdf={pdf} />
              </Stack>
            </Disclosure>
          );
        })}
      </div>
    </DisclosureGroup>
  );
}

/**
 * One scorecard's headline for the sheet's header box: the score, grading agreement and observed range,
 * and the blocker's badge when a calibrated run falls below the line.
 */
export function CardScoreBox({
  card,
  evaluations,
  passingScore,
}: {
  card: RunCardOut;
  evaluations: readonly ScorecardEvaluationOut[];
  passingScore?: number;
}) {
  const { score, error, evaluation } = cardScore(card, evaluations);
  return (
    <SheetBox label="Score">
      {score === null ? (
        <Text tone="muted">{error ? "No score" : "Awaiting score"}</Text>
      ) : (
        <>
          <Inline gap="sm">
            <ScoreMark score={score} size="xl" confidence={(evaluation?.agreement ?? card.agreement)?.level} />
            {passingScore === 50 && score < passingScore && <Stamp tone="blocker">Below 50</Stamp>}
          </Inline>
          {card.low !== null && card.high !== null && (
            <Text tone="muted" size="sm">
              Range {scoreRange(card.low, card.high)}
            </Text>
          )}
        </>
      )}
    </SheetBox>
  );
}

/** The link to the exact revision a card was graded with. */
export function ScorecardUsed({ project, card }: { project: string; card: RunCardOut }) {
  return (
    <Link href={scorecardHref(project, card.url_segment ?? card.scorecard_revision_id)} iconEnd="forward">
      View scorecard used · revision {card.revision_number}
    </Link>
  );
}

/** What one card found: why it failed, if it did, and each criterion's finding. */
function CardFindings({
  card,
  evaluations,
  passingScore,
  pdf,
}: Omit<ResultsProps, "evaluationSummaries" | "project"> & { card: RunCardOut }) {
  const { evaluation, error } = cardScore(card, evaluations);
  return (
    <>
      {error && (
        <ErrorState title="This card could not be scored" compact announce={false}>
          {error}
        </ErrorState>
      )}
      {evaluation && evaluation.criterion_results.length > 0 && (
        <Rows as="ul" padding="md" className="run-findings">
          {evaluation.criterion_results.map((result) => (
            <li key={result.criterion_id}>
              <CriterionFinding result={result} passingScore={passingScore} pdf={pdf} />
            </li>
          ))}
        </Rows>
      )}
    </>
  );
}

/** Display a criterion's score, evidence, and a link to the supporting capture page. */
function CriterionFinding({
  result,
  passingScore,
  pdf,
}: {
  result: CriterionResultOut;
  passingScore?: number;
  pdf?: EvidencePdf;
}) {
  return (
    <Stack gap="sm">
      <Inline gap="md" justify="between" align="baseline" wrap={false}>
        <Text weight="semibold">{result.criterion_title}</Text>
        <span className="run-finding-score">
          <ScoreFigure {...result} />
        </span>
      </Inline>
      <ScoreRuler
        className="run-finding-ruler"
        score={result.score}
        low={result.low}
        high={result.high}
        line={passingScore === 50 ? 50 : undefined}
      />
      <div className="run-finding-notes">
        <MarginNote label="Evidence">{result.evidence}</MarginNote>
        <MarginNote label="To improve" tone="pen" glyph="improve">
          {result.improvement}
        </MarginNote>
      </div>
      <Inline gap="sm">
        <Text tone="muted" size="sm">
          Evidence page {result.page}
        </Text>
        {pdf && <OpenEvidenceButton pdf={pdf} page={result.page} variant="link" />}
      </Inline>
    </Stack>
  );
}
