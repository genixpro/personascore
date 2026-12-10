/**
 * A sheet of card stock: the printed form a result is written on, so a scorecard reads like a real one (a grant
 * reviewer's rubric, a report card) rather than a dashboard. It is warm off-white card stock in the light theme and
 * charcoal card stock in the dark one, a step up from the desk either way, so the kit's own text, links and chips
 * read on it with their usual theme values.
 */
import { createElement, type HTMLAttributes, type ReactNode } from "react";
import { cx } from "@/general/frontend/ui/classes";
import { Heading } from "@/general/frontend/ui/layout/Text";
import "./Paper.css";

export interface SheetProps extends Omit<HTMLAttributes<HTMLElement>, "className"> {
  /** `article` (the default) for a complete result, `section` or `div` for a sheet inside a larger one. */
  as?: "article" | "section" | "div";
  className?: string;
  children?: ReactNode;
}

/** The paper itself: card-stock ground, faint ruling, a soft lift off the desk. */
export function Sheet({ as = "article", className, ...rest }: SheetProps) {
  return createElement(as, { ...rest, className: cx("p-sheet", className) });
}

export interface SheetHeaderProps {
  /** The form's printed title, set in the serif: "Review scorecard". */
  title: ReactNode;
  /** The heading level in the page outline; the look is the same at any level. */
  level?: 1 | 2 | 3;
  /** The typed particulars under the title: what was reviewed, when and by whom. */
  meta?: ReactNode;
  /** The right-hand side of the header: usually a SheetBox with the headline result. */
  aside?: ReactNode;
  /** Anything else in the header block, beneath the title and meta (stamps, a form note). */
  children?: ReactNode;
}

/** The header block of a form: title and particulars on the left, the headline box on the right, a double rule. */
export function SheetHeader({ title, level = 2, meta, aside, children }: SheetHeaderProps) {
  return (
    // A grid, so the headline box can sit at the right beside everything on a wide sheet and straight under the
    // title on a phone, ahead of the notes.
    <header className="p-sheet-header" data-aside={aside ? "" : undefined}>
      <div className="p-sheet-heading">
        <Heading level={level} className="p-sheet-title">
          {title}
        </Heading>
        {meta && <div className="p-sheet-meta">{meta}</div>}
      </div>
      {aside && <div className="p-sheet-aside">{aside}</div>}
      {children && <div className="p-sheet-notes">{children}</div>}
    </header>
  );
}

/** A printed rule across the sheet: single between parts, double where a form closes a block (totals). */
export function SheetRule({ double }: { double?: boolean }) {
  return <hr className="p-sheet-rule" data-double={double ? "" : undefined} />;
}

export interface SheetBoxProps extends Omit<HTMLAttributes<HTMLDivElement>, "className"> {
  /** The box's printed caption, small capitals above its content: "Panel score". */
  label: ReactNode;
  className?: string;
  children?: ReactNode;
}

/** A ruled box on the form with a printed caption, where the headline figure is filled in. */
export function SheetBox({ label, className, children, ...rest }: SheetBoxProps) {
  return (
    <div {...rest} className={cx("p-sheet-box", className)}>
      <span className="p-sheet-caption">{label}</span>
      {children}
    </div>
  );
}

/** The foot of the form: who completed it and when, above a signature rule. */
export function SheetFoot({ children }: { children: ReactNode }) {
  return <footer className="p-sheet-foot">{children}</footer>;
}
