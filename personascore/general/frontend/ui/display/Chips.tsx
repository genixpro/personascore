/**
 * Small inline marks that carry status: severity, change and staleness tags, status marks and figures. Each keeps
 * one meaning in one look across every screen.
 */
import type { PersonaCharacter, PersonaColor } from "@/general/frontend/backend_api/types";
import { humanize } from "./format";
import "./Chips.css";

/** How much something matters. Always shown with its word. */
export type Severity = "high" | "medium" | "low";

const SEVERITY_LABEL: Record<Severity, string> = { high: "High", medium: "Medium", low: "Low" };
const SEVERITY_CLASS: Record<Severity, string> = { high: "sev-high", medium: "sev-med", low: "sev-low" };

/** Red is High only; sun is a fill for Medium only. */
export function SeverityChip({ severity }: { severity: Severity }) {
  return (
    // The `??` fallbacks cover a severity a newer server sends that this build's types do not know yet.
    <span className={`sev ${SEVERITY_CLASS[severity] ?? "sev-low"}`}>
      {/* Read as "Severity: High", so the word is not announced without saying what it rates. */}
      <span className="visually-hidden">Severity: </span>
      {SEVERITY_LABEL[severity] ?? humanize(severity)}
    </span>
  );
}

/**
 * "New" or "Changed" since the previous update. Any other value shows nothing. The tag sits on every row,
 * so its longer meaning is a hover title and screen-reader text rather than a focusable tooltip.
 */
export function ChangeTag({ change }: { change: string | null | undefined }) {
  if (change !== "new" && change !== "changed") return null;
  return (
    <span
      className={`tag tag-${change}`}
      title={change === "new" ? "New since the previous update" : "Changed since the previous update"}
    >
      {change === "new" ? "New" : "Changed"}
      <span className="visually-hidden"> since the previous update</span>
    </span>
  );
}

/**
 * Shown on an item (named by `what`: a scorecard, a report) that rests on something that changed and has not been
 * re-checked yet.
 */
export function OutOfDateTag({ stale, what = "item" }: { stale: boolean | null | undefined; what?: string }) {
  if (!stale) return null;
  return (
    <span
      className="tag tag-outdated"
      title={`Something this ${what} rests on has changed. It has not been re-checked yet.`}
    >
      Out of date
      <span className="visually-hidden">
        : something this {what} rests on has changed and has not been re-checked yet
      </span>
    </span>
  );
}

/**
 * The brand's four status tones (Chips.css `.status-*`): `holds` (the evidence supports it), `open` (partly, or
 * not settled yet), `not-hold` (the evidence contradicts it) and `neutral` (nothing either way).
 */
export type StatusTone = "holds" | "open" | "not-hold" | "neutral";
type GlyphKind = "check" | "ring" | "cross" | "dot";

/** The brand's status glyphs: monoline strokes on a 16px grid, drawn in the current colour. */
function Glyph({ kind }: { kind: GlyphKind }) {
  return (
    <svg className={`glyph glyph-${kind}`} viewBox="0 0 16 16" aria-hidden="true">
      {kind === "check" && <path d="M3 8.5 6.5 12 13 4.5" />}
      {kind === "ring" && <circle cx="8" cy="8" r="4.5" />}
      {kind === "cross" && <path d="M4.5 4.5 11.5 11.5M11.5 4.5 4.5 11.5" />}
      {kind === "dot" && <circle cx="8" cy="8" r="2.5" />}
    </svg>
  );
}

const TONE_GLYPH: Record<StatusTone, GlyphKind> = {
  holds: "check",
  open: "ring",
  "not-hold": "cross",
  neutral: "dot",
};

/**
 * A status: does the evidence hold? Always a glyph and a word with the colour, never colour alone. A module maps
 * its own vocabulary (evidence strength, a job's outcome) to one of the four tones and passes the word to show.
 */
export function StatusMark({ tone, children }: { tone: StatusTone; children: string }) {
  return (
    <span className={`status status-${tone}`}>
      <Glyph kind={TONE_GLYPH[tone]} />
      {children}
    </span>
  );
}

/**
 * A server-provided display value. Figures are set in the mono face; a value that is words
 * ("Present", "Founder") is prose and stays in the text face.
 */
export function Value({ children, className }: { children: string; className?: string }) {
  // Any digit makes it a figure ("$4.8 million", "FY2025"); the mono face with tabular numbers (app.css `.fig`)
  // lines figures up in columns.
  const isFigure = /\d/.test(children);
  return <span className={[isFigure ? "fig" : "value-text", className].filter(Boolean).join(" ")}>{children}</span>;
}

/**
 * The picture for a small slot. A portrait shows its subject from the waist up, with the tools of the job, which is
 * too much figure for a chip or a row: those show the head crop stored beside it. A portrait drawn before the crop
 * existed already frames only the head.
 */
export function faceOf(character: PersonaCharacter): string {
  return character.face ?? character.portrait;
}

/** A project member's persistent identity. A directory preview has no project color yet. */
export function PersonaChip({
  name,
  color,
  character,
  profile,
}: {
  name: string;
  color?: PersonaColor;
  character?: PersonaCharacter | null;
  profile?: boolean;
}) {
  return (
    <span
      className="persona-chip"
      data-color={color}
      data-portrait={character ? (profile ? "profile" : "small") : undefined}
    >
      {character && <img src={faceOf(character)} alt="" />}
      <span>{characterLabel(name, character)}</span>
    </span>
  );
}

/** A usable title while generation is pending, then the name the worker saved beside the portrait. */
export function characterLabel(title: string, character?: PersonaCharacter | null) {
  return character ? `${character.first_name} the ${title}` : title;
}
