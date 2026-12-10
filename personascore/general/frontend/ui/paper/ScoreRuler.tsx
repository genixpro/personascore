/**
 * A score drawn on a 0–100 ruler, like a mark on a calibrated scale: ticks every ten, a dashed line at the
 * threshold, the range from lowest to highest grading as a highlighter band, and the score itself as a firm mark.
 * The ruler is a picture of figures that are always written beside it, so it is hidden from assistive technology
 * and never the only way to read a score. Given an earlier reading (`previous`), it shows a before and after: the
 * earlier band and mark faintly in the lower half, the current ones in the upper half, on one scale.
 */
import type { CSSProperties } from "react";
import { cx } from "@/general/frontend/ui/classes";
import "./Paper.css";

export interface ScoreRulerProps {
  /** The score, 0 to 100. */
  score: number;
  /** The lowest grading; with `high`, drawn as the band. Left out, no band is drawn. */
  low?: number | null;
  high?: number | null;
  /** The threshold to mark with a dashed line (the blocking line); left out, none is drawn. */
  line?: number;
  /** An earlier reading of the same score, drawn faintly beneath the current one to show how it moved. */
  previous?: { score: number; low: number | null; high: number | null };
  /** Print 0, the threshold and 100 under the scale, for a ruler that stands alone or heads a column. */
  scale?: boolean;
  className?: string;
}

/** Keeps a figure on the scale, so a stray value cannot draw outside the ruler. */
function onScale(value: number): number {
  return Math.min(100, Math.max(0, value));
}

/** The ruler. Positions are percentages along it, passed as custom properties so the CSS stays in tokens. */
export function ScoreRuler({ score, low, high, line, previous, scale, className }: ScoreRulerProps) {
  const hasBand = low !== null && low !== undefined && high !== null && high !== undefined;
  const wasLow = previous?.low ?? null;
  const wasHigh = previous?.high ?? null;
  const wasBand = wasLow !== null && wasHigh !== null;
  const style = {
    "--p-score": `${onScale(score)}%`,
    ...(hasBand && { "--p-low": `${onScale(Math.min(low, high))}%`, "--p-high": `${onScale(Math.max(low, high))}%` }),
    ...(line !== undefined && { "--p-line": `${onScale(line)}%` }),
    ...(previous && { "--p-was": `${onScale(previous.score)}%` }),
    ...(wasBand && {
      "--p-was-low": `${onScale(Math.min(wasLow, wasHigh))}%`,
      "--p-was-high": `${onScale(Math.max(wasLow, wasHigh))}%`,
    }),
  } as CSSProperties;
  return (
    <span
      className={cx("p-ruler", className)}
      aria-hidden="true"
      style={style}
      data-scale={scale ? "" : undefined}
      data-compare={previous ? "" : undefined}
    >
      <span className="p-ruler-track">
        {line !== undefined && <span className="p-ruler-line" />}
        {wasBand && <span className="p-ruler-was-band" />}
        {previous && <span className="p-ruler-was-mark" />}
        {hasBand && <span className="p-ruler-band" />}
        <span className="p-ruler-mark" />
      </span>
      {scale && (
        <span className="p-ruler-scale">
          <span>0</span>
          {line !== undefined && <span className="p-ruler-scale-line">{line}</span>}
          <span>100</span>
        </span>
      )}
    </span>
  );
}
