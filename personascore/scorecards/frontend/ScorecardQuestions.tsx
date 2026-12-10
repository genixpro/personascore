/**
 * A scorecard's questions as a rubric card: a level-1 card of the visual system (docs/design/visual-system.md), in
 * the app's own type, so the definition sits with the screen around it. The paper sheet stays for a score result.
 *
 * Each question is a row: its number, the question, and its weight as a short ink meter beside the figure. Rows
 * start closed, so the card reads first as the list of what is asked and how much each counts; a reader opens one
 * to see its anchors (the points a reviewer may give and what earns them), or all of them with "Expand all". A
 * strip under the header divides the card by weight and darkens the open questions' parts: a picture of figures
 * already written on each row, so it is hidden from assistive technology, as the meters are. Weights are shown as
 * shares of the card's total, whatever scale they were stored in.
 */
import { useState, type CSSProperties } from "react";
import type { Key } from "react-aria-components";
import type { Criterion } from "@/general/frontend/backend_api/types";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Disclosure, DisclosureGroup } from "@/general/frontend/ui/collections/Disclosure";
import { count } from "@/general/frontend/ui/display/format";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Fig, Heading, Text } from "@/general/frontend/ui/layout/Text";
import "./ScorecardQuestions.css";

const percent = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 });

/** Each question's share of the card. With no weight at all, the questions count equally rather than dividing by 0. */
export function weightShares(criteria: readonly Criterion[]): number[] {
  const total = criteria.reduce((sum, c) => sum + c.weight, 0);
  return criteria.map((c) => (total > 0 ? c.weight / total : 1 / criteria.length));
}

/** The card's questions as a rubric. Every question starts closed; the reader opens one, or all of them. */
export function ScorecardQuestions({ criteria }: { criteria: readonly Criterion[] }) {
  const [expanded, setExpanded] = useState<Set<Key>>(() => new Set());
  const shares = weightShares(criteria);
  // The meters are drawn against the heaviest question, so the largest fills its track and the rest compare to it.
  const heaviest = Math.max(...shares, 0);
  const anyOpen = criteria.some((c) => expanded.has(c.id));
  const questions = criteria.length === 1 ? "1 criterion" : `${count(criteria.length)} criteria`;
  return (
    <Panel as="section" padding="none" aria-label="Scoring rubric" className="rubric">
      <div className="rubric-head">
        <div className="rubric-title">
          <Heading level={2}>Scoring rubric</Heading>
          <Text size="sm" tone="muted">
            {questions} · each scored 0 to 100 against its anchors
          </Text>
        </div>
        <Button variant="quiet" onPress={() => setExpanded(new Set(anyOpen ? [] : criteria.map((c) => c.id)))}>
          {anyOpen ? "Collapse all" : "Expand all"}
        </Button>
      </div>
      <span className="rubric-strip" aria-hidden="true">
        {criteria.map((c, i) => (
          <span
            key={c.id}
            className="rubric-strip-part"
            data-open={expanded.has(c.id) ? "" : undefined}
            style={{ "--rubric-share": shares[i] } as CSSProperties}
          >
            <span className="rubric-strip-bar" />
            <Fig size="xs">
              C{i + 1} · {percent.format(shares[i])}
            </Fig>
          </span>
        ))}
      </span>
      <DisclosureGroup allowsMultipleExpanded expandedKeys={expanded} onExpandedChange={setExpanded}>
        <ol className="rubric-questions">
          {criteria.map((c, i) => (
            <li key={c.id}>
              <Disclosure
                id={c.id}
                heading={3}
                triggerClassName="rubric-trigger"
                panelClassName="rubric-anchors"
                title={
                  <>
                    <span className="rubric-number fig" aria-hidden="true">
                      {i + 1}
                    </span>
                    <span className="rubric-question">{c.question}</span>{" "}
                    {/* Read as "… · Weight 36%": the meter is a picture of the figure, so only the words are read. */}
                    <span className="rubric-weight">
                      <span className="visually-hidden">· Weight</span>{" "}
                      <span className="rubric-meter" aria-hidden="true">
                        <span
                          className="rubric-meter-fill"
                          style={{ "--rubric-fill": heaviest > 0 ? shares[i] / heaviest : 0 } as CSSProperties}
                        />
                      </span>
                      <Fig weight="semibold">{percent.format(shares[i])}</Fig>
                    </span>
                  </>
                }
              >
                <ol className="rubric-scale" aria-label={`Anchors for criterion ${i + 1}`}>
                  {c.anchors.map((a) => (
                    <li key={a.score} className="rubric-anchor">
                      <span className="rubric-points">
                        <Fig weight="semibold">{a.score}</Fig>{" "}
                        <Text size="xs" tone="muted">
                          points
                        </Text>
                      </span>
                      <span className="rubric-anchor-text">{a.text}</span>
                    </li>
                  ))}
                </ol>
              </Disclosure>
            </li>
          ))}
        </ol>
      </DisclosureGroup>
    </Panel>
  );
}
