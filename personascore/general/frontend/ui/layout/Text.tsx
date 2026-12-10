import { createElement, type HTMLAttributes, type ReactNode, type Ref } from "react";
import { cx } from "@/general/frontend/ui/classes";
import { count as formatCount } from "@/general/frontend/ui/display/format";
import "./Text.css";

/** A step on the type scale (tokens.json: text-xs 12px … text-2xl 40px). */
export type TextSize = "xs" | "sm" | "md" | "lg" | "xl" | "2xl";

interface TextBase extends Omit<HTMLAttributes<HTMLElement>, "className"> {
  className?: string;
  children?: ReactNode;
}

export interface HeadingProps extends TextBase {
  level: 1 | 2 | 3 | 4;
  /** The size, when it should differ from the level's usual one (1: xl, 2: lg, 3: md, 4: sm). */
  size?: TextSize;
  /** The 2px ink rule beneath, which opens a block of a page. */
  ruled?: boolean;
  /** For moving focus to the heading when its content opens. */
  ref?: Ref<HTMLHeadingElement>;
}

/** A heading. The level is the page outline; the size is how it looks. */
export function Heading({ level, size, ruled, className, ...rest }: HeadingProps) {
  return createElement(`h${level}`, {
    ...rest,
    className: cx("t-heading", className),
    "data-size": size,
    "data-ruled": ruled ? "" : undefined,
  });
}

export interface TextProps extends TextBase {
  as?: "span" | "p" | "div" | "strong" | "em" | "small";
  size?: TextSize;
  /** `muted` for secondary text, `faint` for captions; never colour alone for meaning. */
  tone?: "ink" | "muted" | "faint";
  weight?: "regular" | "medium" | "semibold";
  /** Keep to one line, cutting off with an ellipsis. */
  truncate?: boolean;
}

/** Text on the type scale. Prose uses the sans face; for figures use Fig. */
export function Text({ as = "span", size, tone, weight, truncate, className, ...rest }: TextProps) {
  return createElement(as, {
    ...rest,
    className: cx("t-text", className),
    "data-size": size,
    "data-tone": tone,
    "data-weight": weight,
    "data-truncate": truncate ? "" : undefined,
  });
}

export interface FigProps extends TextBase {
  size?: TextSize;
  weight?: "regular" | "medium" | "semibold";
}

/** A figure: the mono face with even digit widths, so columns of numbers line up. */
export function Fig({ size, weight, className, ...rest }: FigProps) {
  return <span {...rest} className={cx("fig", className)} data-size={size} data-weight={weight} />;
}

/** The muted count after a heading: "Mentions 15". A real space keeps the two words apart when read aloud. */
export function Count({ n }: { n: number }) {
  return (
    <>
      {" "}
      <span className="h-count fig">{formatCount(n)}</span>
    </>
  );
}

export interface FactsProps extends Omit<HTMLAttributes<HTMLDListElement>, "className"> {
  className?: string;
  /** `side` puts each label beside its value; `stacked` (the default) puts it above. */
  layout?: "stacked" | "side";
  children?: ReactNode;
}

/** Labels with their values: a description list. Children are Fact. */
export function Facts({ layout = "stacked", className, ...rest }: FactsProps) {
  return <dl {...rest} className={cx("t-facts", className)} data-layout={layout} />;
}

/** One label and its value inside Facts. */
export function Fact({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className="t-fact">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}
