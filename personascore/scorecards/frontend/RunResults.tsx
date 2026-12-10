/** Per-card scores and evidence from the run's shared capture. */
import type { CriterionResultOut, RunCardOut, ScoredEvaluationOut } from "@/general/frontend/backend_api/types";
import { Disclosure, DisclosureGroup } from "@/general/frontend/ui/collections/Disclosure";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Rows } from "@/general/frontend/ui/layout/Panel";
import { ErrorState } from "@/general/frontend/ui/layout/States";
import { Fig, Text } from "@/general/frontend/ui/layout/Text";
import { Grade, MarginNote, Stamp } from "@/general/frontend/ui/paper/Marks";
import { ScoreRuler } from "@/general/frontend/ui/paper/ScoreRuler";
import { OpenCaptureButton, type CapturePdf } from "./capturePdf";
import { letterGrade, scoreRange, wholeScore } from "./format";
import { scorecardHref } from "./links";
import "./RunResults.css";

/** List the selected cards in order, including slots whose evaluations are still pending. */
export function RunResults({
  project,
  cards,
  evaluations,
  passingScore,
  pdf,
}: {
  project: string;
  cards: readonly RunCardOut[];
  evaluations: readonly ScoredEvaluationOut[];
  passingScore?: number;
  pdf?: CapturePdf;
}) {
  return (
    <DisclosureGroup allowsMultipleExpanded defaultExpandedKeys={cards.length === 1 ? [cards[0].card_id] : []}>
      <Stack gap="md">
        {cards.map((card) => {
          // Show a persisted evaluation even if its list summary has not arrived yet.
          const evaluation = evaluations.find((item) => item.card_id === card.card_id);
          const score = evaluation?.total ?? card.score;
          return (
            <Disclosure
              key={card.card_id}
              id={card.card_id}
              heading={3}
              triggerClassName="verdict-trigger"
              panelClassName="verdict-findings"
              title={
                <Inline as="span" gap="md">
                  <Text weight="semibold">{card.name}</Text>
                  {score === null ? (
                    <Text tone="muted">{card.error || evaluation?.error ? "No score" : "Awaiting score"}</Text>
                  ) : (
                    <>
                      <Fig weight="semibold">{wholeScore(score)}</Fig>
                      <Grade letter={letterGrade(score, passingScore)} circled size="sm" />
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
                <Link href={scorecardHref(project, card.url_segment ?? card.card_id)} iconEnd="forward">
                  View scorecard used · version {card.version}
                </Link>
                {(card.error || evaluation?.error) && (
                  <ErrorState title="This card could not be scored" compact announce={false}>
                    {card.error || evaluation?.error}
                  </ErrorState>
                )}
                {evaluation && evaluation.criteria.length > 0 && (
                  <Rows as="ul" ruledTop>
                    {evaluation.criteria.map((result) => (
                      <li key={result.criterion_id}>
                        <CriterionFinding result={result} passingScore={passingScore} pdf={pdf} />
                      </li>
                    ))}
                  </Rows>
                )}
              </Stack>
            </Disclosure>
          );
        })}
      </Stack>
    </DisclosureGroup>
  );
}

/** A score and, fainter, its range: "70 (65–75)". Figures are set in the mono face so columns line up. */
export function ScoreFigure({ score, low, high }: { score: number; low: number; high: number }) {
  return (
    <>
      <Fig weight="semibold">{wholeScore(score)}</Fig>{" "}
      <Text tone="faint" className="fig">
        ({scoreRange(low, high)})
      </Text>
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
  pdf?: CapturePdf;
}) {
  return (
    <Stack gap="sm">
      <Inline gap="md" justify="between" align="baseline" wrap={false}>
        <Text weight="semibold">{result.question}</Text>
        <span className="run-finding-score">
          <ScoreFigure score={result.score} low={result.low} high={result.high} />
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
        <MarginNote label="To improve" tone="pen">
          {result.improvement}
        </MarginNote>
      </div>
      <Inline gap="sm">
        <Text tone="muted" size="sm">
          Page {result.page} of the capture
        </Text>
        {pdf && <OpenCaptureButton pdf={pdf} page={result.page} variant="link" />}
      </Inline>
    </Stack>
  );
}
