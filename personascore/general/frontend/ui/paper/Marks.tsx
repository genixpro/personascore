/**
 * The marks on a sheet: a letter grade (framed for a headline), a stamp for a verdict, and a note. Each is words
 * first. On screen they are flat and in the system's colours; printed, the framed grade, a blocking stamp and a
 * `pen` note are in red pen, as a form is marked by hand (Paper.css). The kit does not decide grades: the caller
 * passes the letter (scorecards/frontend/format.ts `letterGrade`).
 */
import type { ReactNode } from "react";
import { cx } from "@/general/frontend/ui/classes";
import { UiGlyph, type UiGlyphName } from "@/general/frontend/ui/display/UiGlyph";
// A stamp is drawn as the kit's severity badge, so red has one definition.
import "@/general/frontend/ui/display/Chips.css";
import "./Paper.css";

export interface GradeProps {
  /** The letter, as the caller's scale gives it: "B+", "F". */
  letter: string;
  /** Frame it as a chip, as a headline grade is shown; on paper the frame is a red-pen circle. */
  circled?: boolean;
  /** `sm` beside a figure in a table, `md` (the default) on a line, `lg` in the header box. */
  size?: "sm" | "md" | "lg";
}

/** A letter grade. A screen reader hears "grade B+", never a bare letter that could be read as a word. */
export function Grade({ letter, circled, size = "md" }: GradeProps) {
  return (
    <span className="p-grade" data-circled={circled ? "" : undefined} data-size={size}>
      <span className="visually-hidden">grade </span>
      {letter}
    </span>
  );
}

export interface StampProps {
  /** `blocker` is a high-severity badge, for a verdict that stops; `clear` a neutral one, for one that passes. */
  tone: "blocker" | "clear";
  children: ReactNode;
}

/** A verdict as a badge. Always says what it means. */
export function Stamp({ tone, children }: StampProps) {
  return (
    <span className={cx("sev", tone === "blocker" ? "sev-high" : "sev-low", "p-stamp")} data-tone={tone}>
      {children}
    </span>
  );
}

export interface MarginNoteProps {
  /** What the note is: "Evidence", "To improve". The small label above it. */
  label: ReactNode;
  /** A glyph before the label, which tells one kind of note from another without colour: `improve`. */
  glyph?: UiGlyphName;
  /** `ink` for the reviewer's reading of the page, `pen` for what they ask to change. Only paper shows the pen. */
  tone?: "ink" | "pen";
  children: ReactNode;
}

/** A reviewer's note beside a criterion: its label, then the note in the body type. */
export function MarginNote({ label, glyph, tone = "ink", children }: MarginNoteProps) {
  return (
    <div className="p-note" data-tone={tone}>
      <span className="p-note-label">
        {glyph && <UiGlyph name={glyph} />}
        {label}
      </span>
      <p className="p-note-text">{children}</p>
    </div>
  );
}
