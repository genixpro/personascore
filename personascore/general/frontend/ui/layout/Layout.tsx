import { createElement, type HTMLAttributes, type ReactNode } from "react";
import { cx } from "@/general/frontend/ui/classes";
import "./Layout.css";

/** A step on the spacing scale (tokens.json: space-2xs … space-3xl). */
export type Space = "none" | "2xs" | "xs" | "sm" | "md" | "lg" | "xl" | "2xl" | "3xl";

/** The block elements a layout box may render as. */
export type BoxElement =
  | "div"
  | "section"
  | "article"
  | "aside"
  | "header"
  | "footer"
  | "nav"
  | "main"
  | "ul"
  | "ol"
  | "li"
  | "dl"
  | "form"
  | "p"
  | "span";

interface BoxProps extends Omit<HTMLAttributes<HTMLElement>, "className"> {
  as?: BoxElement;
  className?: string;
  children?: ReactNode;
}

function box(base: string, { as = "div", className, ...rest }: BoxProps, data: Record<string, string | undefined>) {
  const attrs: Record<string, string> = {};
  for (const [k, v] of Object.entries(data)) if (v !== undefined) attrs[`data-${k}`] = v;
  return createElement(as, { ...rest, ...attrs, className: cx(base, className) });
}

export interface StackProps extends BoxProps {
  /** The space between children. */
  gap?: Space;
  /** How children line up across: stretched to full width (the default), or kept to their own width. */
  align?: "stretch" | "start" | "center" | "end";
}

/** Children one under another, a token's space apart. Use it instead of margins. */
export function Stack({ gap = "md", align, ...props }: StackProps) {
  return box("l-stack", props, { gap, align });
}

export interface InlineProps extends BoxProps {
  /** The space between children; `gapY` sets the space between wrapped lines, if different. */
  gap?: Space;
  gapY?: Space;
  /** Vertical alignment. `baseline` lines up text of different sizes. */
  align?: "baseline" | "center" | "start" | "end" | "stretch";
  /** `between` puts the first child at the start and the last at the end. */
  justify?: "start" | "between" | "end" | "center";
  /** Children wrap onto new lines when there is no room (the default); `false` keeps one line. */
  wrap?: boolean;
}

/** Children side by side, wrapping when needed: tags, actions, a value and its source. */
export function Inline({ gap = "xs", gapY, align = "center", justify, wrap = true, ...props }: InlineProps) {
  return box("l-inline", props, { gap, "gap-y": gapY, align, justify, nowrap: wrap ? undefined : "" });
}

/** Inside an Inline, takes the free space so what follows sits at the end. */
export function Spacer() {
  return <span className="l-spacer" aria-hidden="true" />;
}

export interface ColumnsProps extends BoxProps {
  /**
   * The column widths: equal halves, two-thirds and a third (either way), a fixed 360px list
   * beside the rest, or the rest beside a fixed 320px rail at the end (what a result rests on, next to it).
   */
  layout?: "1:1" | "2:1" | "1:2" | "list" | "rail";
  gap?: Space;
  /** Below this width of the page area the columns stack: 640, 860 (the default) or 1120 px. */
  collapse?: "sm" | "md" | "lg";
  align?: "start" | "stretch";
}

/** Two columns side by side that stack into one when the page area is narrow. */
export function Columns({ layout = "1:1", gap = "lg", collapse = "md", align = "start", ...props }: ColumnsProps) {
  return box("l-columns", props, { layout, gap, collapse, align });
}

export interface GridProps extends BoxProps {
  /** The narrowest a cell may be before the grid makes fewer columns: 11, 16, 24 or 32 rem. */
  min?: "xs" | "sm" | "md" | "lg";
  gap?: Space;
}

/** As many equal columns as fit: tiles, cards. */
export function Grid({ min = "sm", gap = "md", ...props }: GridProps) {
  return box("l-grid", props, { min, gap });
}
