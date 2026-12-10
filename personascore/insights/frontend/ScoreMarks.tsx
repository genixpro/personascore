/**
 * How the overview writes a score and a change, the same in Next up and in each lens: a score as the kit's dial
 * with its figure, its agreement diamond when the run has one, and its range; a change with its sign and whether
 * it is beyond noise, in the revision review's words.
 */
import { ScoreMark, type MeasureSize } from "@/general/frontend/ui/display/Measures";
import { scoreRange } from "@/general/frontend/ui/display/scoreFormat";
import { Inline } from "@/general/frontend/ui/layout/Layout";
import { Text } from "@/general/frontend/ui/layout/Text";
import { changeBetween } from "@/scorecards/frontend/compare";
import { signedChange } from "@/scorecards/frontend/format";
import type { ScorecardScore } from "./overview";

/** A score as the shared mark, then its range. `size` follows the kit: a row, a line, a card or a headline. */
export function ScoreFigure({ entry, size = "md" }: { entry: ScorecardScore; size?: MeasureSize }) {
  return (
    <Inline as="span" gap="xs" wrap={false} className="overview-score">
      <ScoreMark score={entry.score} size={size} confidence={entry.summary.agreement?.level} />
      {entry.low !== null && entry.high !== null && (
        <Text size="sm" tone="muted">
          {scoreRange(entry.low, entry.high)}
        </Text>
      )}
    </Inline>
  );
}

/** "+22, beyond noise": the change from one score of a card to the next on the same page. */
export function ChangeNote({ before, after }: { before: ScorecardScore; after: ScorecardScore }) {
  const change = changeBetween(before, after);
  return (
    <Text size="sm" weight={change.real ? "semibold" : "regular"} tone={change.real ? "ink" : "muted"}>
      {`${signedChange(change.delta)}, ${change.real ? "beyond noise" : "within noise"}`}
    </Text>
  );
}
