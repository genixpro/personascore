/** A measured score and its observed range, including historical results without agreement data. */
import type { Agreement, CardListing } from "@/general/frontend/backend_api/types";
import { confidenceWord, ScoreMark } from "@/general/frontend/ui/display/Measures";
import { Text } from "@/general/frontend/ui/layout/Text";
import { Link } from "@/general/frontend/ui/controls/Link";
import { formatDate } from "@/general/frontend/ui/display/format";
import { scoreRange, scoreWithRange } from "@/general/frontend/ui/display/scoreFormat";
import { scoreRunHref } from "@/general/frontend/navigation/scoreRunHref";

export function ScoreFigure({
  score,
  low,
  high,
  agreement,
}: {
  score: number;
  low: number | null;
  high: number | null;
  agreement?: Agreement | null;
}) {
  return (
    <>
      <ScoreMark score={score} size="sm" confidence={agreement?.level} />
      {low !== null && high !== null && (
        <>
          {" "}
          <Text tone="faint" className="fig">
            ({scoreRange(low, high)})
          </Text>
        </>
      )}
    </>
  );
}

/** Latest evaluated content, including the rubric revision when it differs from the one on screen. */
export function LastScore({ project, card }: { project: string; card: CardListing }) {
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
      Last score{" "}
      <Link
        href={scoreRunHref(project, last.run_id)}
        aria-label={`Last score of ${card.name}: ${value}${last.agreement ? ", " + agreementLabel(last.agreement.level) : ""}`}
      >
        <ScoreFigure {...last} />
      </Link>{" "}
      <Text as="span" tone="muted">
        · {formatDate(last.scored_at)}
        {last.source_label && ` · ${last.source_label}`}
        {last.revision_number && last.revision_number !== card.revision_number && ` · revision ${last.revision_number}`}
      </Text>
    </Text>
  );
}

export function agreementLabel(level: Agreement["level"]) {
  return `${confidenceWord(level)} grading agreement`;
}
