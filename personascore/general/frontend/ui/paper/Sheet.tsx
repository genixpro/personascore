/**
 * The sheet a score result is written on: a header with the result's title and its headline box, the findings, a
 * foot. On screen it is one of the system's cards, in the system's type and colours. Printed, it is alone on the
 * paper (Page's print="sheet") and takes the look of a form: card stock, a serif title, a double rule (Paper.css).
 * Some of a form's particulars are for paper only, because the screen around the sheet already states them.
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

/** The sheet itself: a card on screen, the paper when printed. */
export function Sheet({ as = "article", className, ...rest }: SheetProps) {
  return createElement(as, { ...rest, className: cx("p-sheet", className) });
}

export interface SheetHeaderProps {
  /** The result's title: the scorecard's name, "Revision review". */
  title: ReactNode;
  /** The heading level in the page outline; the look is the same at any level. */
  level?: 1 | 2 | 3;
  /** The particulars under the title: what was reviewed, when and by whom. */
  meta?: ReactNode;
  /** `paper`: the particulars are printed but left off the screen, whose own header already states them. */
  metaOn?: "paper";
  /** The right-hand side of the header: usually a SheetBox with the headline result. */
  aside?: ReactNode;
  /** Anything else in the header block, beneath the title and meta (stamps, a form note). */
  children?: ReactNode;
}

/** The header block: title and particulars on the left, the headline box on the right, a rule beneath. */
export function SheetHeader({ title, level = 2, meta, metaOn, aside, children }: SheetHeaderProps) {
  return (
    // A grid, so the headline box can sit at the right beside everything on a wide sheet and straight under the
    // title on a phone, ahead of the notes.
    <header className="p-sheet-header" data-aside={aside ? "" : undefined}>
      <div className="p-sheet-heading">
        <Heading level={level} className="p-sheet-title">
          {title}
        </Heading>
        {meta && <div className={cx("p-sheet-meta", metaOn === "paper" && "print-only")}>{meta}</div>}
      </div>
      {aside && <div className="p-sheet-aside">{aside}</div>}
      {children && <div className="p-sheet-notes">{children}</div>}
    </header>
  );
}

/** A rule across the sheet: a hairline between parts, the ink rule (`double`) where a block closes (totals). */
export function SheetRule({ double }: { double?: boolean }) {
  return <hr className="p-sheet-rule" data-double={double ? "" : undefined} />;
}

export interface SheetBoxProps extends Omit<HTMLAttributes<HTMLDivElement>, "className"> {
  /** The box's small label above its content: "Score". */
  label: ReactNode;
  className?: string;
  children?: ReactNode;
}

/** The ink-framed box that holds the headline figure, under its label. */
export function SheetBox({ label, className, children, ...rest }: SheetBoxProps) {
  return (
    <div {...rest} className={cx("p-sheet-box", className)}>
      <span className="p-sheet-caption">{label}</span>
      {children}
    </div>
  );
}

/**
 * The foot of the sheet: who completed it and when, or a closing note. `on="paper"` keeps a sign-off for the
 * printed sheet, where nothing else says it.
 */
export function SheetFoot({ on, children }: { on?: "paper"; children: ReactNode }) {
  return <footer className={cx("p-sheet-foot", on === "paper" && "print-only")}>{children}</footer>;
}
