/**
 * The reviewer's marks on a sheet, in red pen: a letter grade (circled for a headline), a stamp for a verdict,
 * and a margin note. Each is words first; the pen colour, circle and tilt only make them look written on. The
 * kit does not decide grades: the caller passes the letter (scorecards/frontend/format.ts `letterGrade`).
 */
import type { ReactNode } from "react";
import "./Paper.css";

export interface GradeProps {
  /** The letter, as the caller's scale gives it: "B+", "F". */
  letter: string;
  /** Draw it in a red-pen circle, as a headline grade is marked. */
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
  /** `blocker` in red pen for a verdict that stops; `clear` in the form's ink for one that passes. */
  tone: "blocker" | "clear";
  children: ReactNode;
}

/** A rubber-stamped verdict: ruled box, spaced capitals, a slight tilt. Always says what it means. */
export function Stamp({ tone, children }: StampProps) {
  return (
    <span className="p-stamp" data-tone={tone}>
      {children}
    </span>
  );
}

export interface MarginNoteProps {
  /** What the note is: "Evidence", "To improve". Printed small above it. */
  label: ReactNode;
  /** `ink` for the reviewer's reading of the page, `pen` for what they ask to change. */
  tone?: "ink" | "pen";
  children: ReactNode;
}

/** A reviewer's note beside a criterion, set in the serif as if written in the margin. */
export function MarginNote({ label, tone = "ink", children }: MarginNoteProps) {
  return (
    <div className="p-note" data-tone={tone}>
      <span className="p-note-label">{label}</span>
      <p className="p-note-text">{children}</p>
    </div>
  );
}
