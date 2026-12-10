/**
 * Measures: the two glyph scales that stand for a score and for how far to trust it, and the marks that frame them.
 *
 * A score is a dial, after the logo's: an open gauge whose arc fills and whose needle swings clockwise as the score
 * rises, in thirteen steps. Confidence is a diamond that takes shape: dotted, then broken strokes, then a closed
 * outline, then one with a core, then solid. The two never share a silhouette, so neither is read as the other.
 *
 * Both are drawn from their level by one function each, on the 16px grid UiGlyph uses, and only at the kit's four
 * sizes, so a level is the same picture on every screen. A glyph is a picture of a figure or a word: screens use
 * the marks (`ScoreMark`, `ConfidenceMark`), which always say what the glyph shows.
 */
import { cx } from "@/general/frontend/ui/classes";
import "./Measures.css";

/** The sizes a measure is drawn at: `sm` in a table row, `md` on a line of text, `lg` in a card, `xl` as a headline. */
export type MeasureSize = "sm" | "md" | "lg" | "xl";

/**
 * The lowest score of each level of the score scale. Three levels cover everything under 50, where a few points
 * either way change nothing a founder would do; from 50 there is a level every five points.
 */
export const SCORE_LEVEL_FLOORS = [0, 20, 35, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95] as const;

const TOP_SCORE_LEVEL = SCORE_LEVEL_FLOORS.length - 1;

/**
 * A score's level, 0 to 12. Taken from the score as printed (a whole number), so the glyph and the figure beside
 * it never disagree: 49.6 prints as "50" and is drawn as 50.
 */
export function scoreLevel(score: number): number {
  const printed = Math.round(Math.min(100, Math.max(0, score)));
  return SCORE_LEVEL_FLOORS.findLastIndex((floor) => printed >= floor);
}

/** The levels of the confidence scale, least to most. */
export const CONFIDENCE_LEVELS = [1, 2, 3, 4, 5] as const;
export type ConfidenceLevel = (typeof CONFIDENCE_LEVELS)[number];

const CONFIDENCE_WORD: Record<ConfidenceLevel, string> = {
  1: "Very low",
  2: "Low",
  3: "Moderate",
  4: "High",
  5: "Very high",
};

export function confidenceWord(level: ConfidenceLevel) {
  return CONFIDENCE_WORD[level];
}

// The dial: its pivot, the radius of its arc and the reach of its needle, on the 16px grid. The arc is open at the
// bottom and runs 270 degrees, from half past seven round to half past four.
const PIVOT = { x: 8, y: 8.6 };
const ARC_RADIUS = 6.25;
const NEEDLE_REACH = 4.2;
const SWEEP_START = -135;
const SWEEP = 270;

/** A point on the dial: `degrees` clockwise from straight up, `radius` out from the pivot. */
function onDial(degrees: number, radius: number): string {
  const radians = (degrees * Math.PI) / 180;
  const x = PIVOT.x + radius * Math.sin(radians);
  const y = PIVOT.y - radius * Math.cos(radians);
  return `${x.toFixed(2)} ${y.toFixed(2)}`;
}

/** The dial's arc from its start round to `degrees`. */
function arcTo(degrees: number): string {
  const long = degrees - SWEEP_START > 180 ? 1 : 0;
  return `M${onDial(SWEEP_START, ARC_RADIUS)}A${ARC_RADIUS} ${ARC_RADIUS} 0 ${long} 1 ${onDial(degrees, ARC_RADIUS)}`;
}

export interface ScoreGlyphProps {
  /** The score, 0 to 100. */
  score: number;
  size?: MeasureSize;
  className?: string;
}

/** The score dial alone. Decorative: use `ScoreMark` unless the figure is already written beside it. */
export function ScoreGlyph({ score, size = "md", className }: ScoreGlyphProps) {
  const level = scoreLevel(score);
  const degrees = SWEEP_START + (SWEEP * level) / TOP_SCORE_LEVEL;
  return (
    <svg
      className={cx("measure-glyph", className)}
      data-measure="score"
      data-level={level}
      data-size={size}
      viewBox="0 0 16 16"
      aria-hidden="true"
    >
      <path className="measure-track" d={arcTo(SWEEP_START + SWEEP)} />
      {level > 0 && <path d={arcTo(degrees)} />}
      <path d={`M${PIVOT.x} ${PIVOT.y}L${onDial(degrees, NEEDLE_REACH)}`} />
      <circle className="measure-solid" cx={PIVOT.x} cy={PIVOT.y} r="1" />
    </svg>
  );
}

// The diamond, its four sides with the corners left open, and its core.
const DIAMOND = "M8 1.6 14.4 8 8 14.4 1.6 8Z";
const DIAMOND_SIDES = "M9.41 3.01 12.99 6.59M12.99 9.41 9.41 12.99M6.59 12.99 3.01 9.41M3.01 6.59 6.59 3.01";
const DIAMOND_CORE = "M8 5.2 10.8 8 8 10.8 5.2 8Z";

export interface ConfidenceGlyphProps {
  level: ConfidenceLevel;
  size?: MeasureSize;
  className?: string;
}

/** The confidence diamond alone. Decorative: use `ConfidenceMark` unless the level is already written beside it. */
export function ConfidenceGlyph({ level, size = "md", className }: ConfidenceGlyphProps) {
  return (
    <svg
      className={cx("measure-glyph", className)}
      data-measure="confidence"
      data-level={level}
      data-size={size}
      viewBox="0 0 16 16"
      aria-hidden="true"
    >
      {/* Twelve dots: one on each corner and two along each side. */}
      {level === 1 && <path d={DIAMOND} pathLength={12} strokeDasharray="0 1" />}
      {level === 2 && <path d={DIAMOND_SIDES} />}
      {(level === 3 || level === 4) && <path d={DIAMOND} />}
      {level === 4 && <path className="measure-solid" d={DIAMOND_CORE} />}
      {level === 5 && <path className="measure-solid" d={DIAMOND} />}
    </svg>
  );
}

interface MarkFrame {
  size?: MeasureSize;
  /** Draw the mark as a chip, for where it stands alone (a card's corner, a list row) rather than in a line or cell. */
  framed?: boolean;
  className?: string;
}

export interface ScoreMarkProps extends MarkFrame {
  /** The score, 0 to 100. Printed as a whole number. */
  score: number;
  /** Print the figure beside the dial (the default). Without it the mark is the dial alone, still read as the score. */
  figure?: boolean;
  /** How far to trust the score: adds the confidence diamond after the figure. */
  confidence?: ConfidenceLevel;
}

/** A score in its standard frame: the dial, then the figure. A screen reader hears "Score 72". */
export function ScoreMark({ score, figure = true, confidence, size = "md", framed, className }: ScoreMarkProps) {
  const printed = String(Math.round(Math.min(100, Math.max(0, score))));
  return (
    <span className={cx("measure", className)} data-size={size} data-framed={framed ? "" : undefined}>
      <ScoreGlyph score={score} size={size} />
      {figure ? (
        <>
          <span className="visually-hidden">Score </span>
          <span className="fig measure-figure">{printed}</span>
        </>
      ) : (
        <span className="visually-hidden">Score {printed}</span>
      )}
      {confidence !== undefined && (
        <>
          <ConfidenceGlyph level={confidence} size={size} />
          <span className="visually-hidden">, {CONFIDENCE_WORD[confidence].toLowerCase()} confidence</span>
        </>
      )}
    </span>
  );
}

export interface ConfidenceMarkProps extends MarkFrame {
  level: ConfidenceLevel;
  /** Print the level's word beside the diamond (the default). Without it the mark is the diamond alone. */
  word?: boolean;
}

/** A confidence level in its standard frame: the diamond, then its word. A screen reader hears "High confidence". */
export function ConfidenceMark({ level, word = true, size = "md", framed, className }: ConfidenceMarkProps) {
  return (
    <span className={cx("measure", className)} data-size={size} data-framed={framed ? "" : undefined}>
      <ConfidenceGlyph level={level} size={size} />
      {word ? (
        <>
          <span className="measure-word">{CONFIDENCE_WORD[level]}</span>
          <span className="visually-hidden"> confidence</span>
        </>
      ) : (
        <span className="visually-hidden">{CONFIDENCE_WORD[level]} confidence</span>
      )}
    </span>
  );
}
