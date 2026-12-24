/**
 * How a grading model is drawn: its character (ModelFace), how hard it thinks (EffortMeter), the scores it gives
 * (ScoreBlocks) and how much it counts beside others (WeightBar). They share the maker's colour, so a row of blocks is matched to its model at a glance.
 *
 * The character is the maker's mark on a tile with a pair of eyes under it, which open wider the harder the model
 * thinks. It is decoration and never stands alone: put the model's name (`modelName`) beside it. The meter and the
 * blocks carry their value in words.
 */
import { cx } from "@/general/frontend/ui/classes";
import { plural } from "./format";
import { MODEL_MARKS } from "./modelMarks";
import "./ModelFace.css";

type Maker = keyof typeof MODEL_MARKS | "other";

/** Every thinking level a model can have, least first, with its word and how far the eyes open. */
const EFFORTS: Readonly<Record<string, { word: string; bars: number; eye: number }>> = {
  low: { word: "Low", bars: 1, eye: 1.3 },
  medium: { word: "Medium", bars: 2, eye: 2.7 },
  high: { word: "High", bars: 3, eye: 3.8 },
  xhigh: { word: "Extra high", bars: 4, eye: 4.3 },
  max: { word: "Maximum", bars: 5, eye: 4.8 },
};

/** The names people know the hosted models by. A model an operator adds keeps the name they gave it. */
const NAMES: Readonly<Record<string, string>> = {
  "gpt-6-luna": "GPT-6 Luna",
  "gpt-6-sol": "GPT-6 Sol",
  "claude-haiku-5-5": "Claude Haiku 5.5",
  "claude-opus-5-5": "Claude Opus 5.5",
  "gemini-3.1-flash-lite": "Gemini 3.1 Flash Lite",
  "gemini-3.8-flash": "Gemini 3.8 Flash",
};

/** A model id without the connection it is reached through: `openai:operator-model` is `operator-model`. */
const bare = (model: string) => model.slice(model.indexOf(":") + 1);

/**
 * Who made a model, from its own name. The connection before the colon is not used, because many servers speak
 * OpenAI's protocol for models OpenAI did not make.
 */
function makerOf(model: string): Maker {
  const name = bare(model);
  if (name.startsWith("gpt-")) return "openai";
  if (name.startsWith("claude-")) return "claude";
  if (name.startsWith("gemini-")) return "gemini";
  return "other";
}

/** What to call a model on screen. */
export function modelName(model: string): string {
  return NAMES[bare(model)] ?? bare(model);
}

/** What to call a thinking level on screen. */
export function effortWord(effort: string): string {
  return EFFORTS[effort]?.word ?? effort;
}

/** Thinking levels from least to most. A level we do not know goes last. */
export function sortEfforts(efforts: readonly string[]): string[] {
  const rank = (effort: string) => EFFORTS[effort]?.bars ?? Infinity;
  // Two unknown levels compare as equal, so they keep the order they came in.
  return efforts.toSorted((a, b) => (rank(a) === rank(b) ? 0 : rank(a) - rank(b)));
}

export interface ModelFaceProps {
  /** The model's id. */
  model: string;
  /** Its thinking level, which sets how wide the eyes are open. */
  effort: string;
  /** `sm` in a list of figures, `md` in a row, `lg` where the model is what is being chosen. */
  size?: "sm" | "md" | "lg";
}

/** A model's character. Its eyes blink now and then, unless the reader asked for less motion. */
export function ModelFace({ model, effort, size = "md" }: ModelFaceProps) {
  const maker = makerOf(model);
  const eye = (EFFORTS[effort] ?? EFFORTS.medium).eye;
  return (
    <svg className="model-face" data-maker={maker} data-size={size} viewBox="0 0 48 48" aria-hidden="true">
      <rect className="model-face-tile" width="48" height="48" rx="14" />
      {maker === "other" ? (
        <text className="model-face-initial" x="24" y="25" textAnchor="middle">
          {bare(model).charAt(0).toUpperCase()}
        </text>
      ) : (
        <path transform="translate(13 6) scale(.9167)" d={MODEL_MARKS[maker]} />
      )}
      <g className="model-face-eyes">
        <ellipse cx="17" cy="37.5" rx="3" ry={eye} />
        <ellipse cx="31" cy="37.5" rx="3" ry={eye} />
      </g>
    </svg>
  );
}

/** A thinking level as rising bars and its word. Three bars are usual; the two highest levels add their own. */
export function EffortMeter({ effort, stacked }: { effort: string; stacked?: boolean }) {
  const on = EFFORTS[effort]?.bars ?? 0;
  return (
    <span className={cx("effort", stacked && "effort-stacked")}>
      <span className="effort-bars" aria-hidden="true">
        {Array.from({ length: Math.max(3, on) }, (_, i) => (
          <span key={i} className="effort-bar" data-level={i + 1} data-on={i < on ? "" : undefined} />
        ))}
      </span>
      {effortWord(effort)}
    </span>
  );
}

/** One block for each score a model gives, in its maker's colour. */
export function ScoreBlocks({ model, count }: { model: string; count: number }) {
  return (
    <span className="score-blocks" data-maker={makerOf(model)}>
      {Array.from({ length: count }, (_, i) => (
        <span key={i} className="score-block" aria-hidden="true" />
      ))}
      <span className="visually-hidden">{plural(count, "score")}</span>
    </span>
  );
}

/** How much each model counts, as one bar split between them. Decoration: list the shares in words beside it. */
export function WeightBar({ parts }: { parts: readonly { key: string; model: string; weight: number }[] }) {
  return (
    <span className="weight-bar" aria-hidden="true">
      {parts.map(({ key, model, weight }) => (
        <span key={key} data-maker={makerOf(model)} style={{ flexGrow: weight }} />
      ))}
    </span>
  );
}
