import { createElement, type HTMLAttributes, type ReactNode } from "react";
import { cx } from "@/general/frontend/ui/classes";
import type { BoxElement } from "./Layout";
import "./Layout.css";
import "./Panel.css";

export interface PanelProps extends Omit<HTMLAttributes<HTMLElement>, "className"> {
  as?: BoxElement;
  className?: string;
  children?: ReactNode;
  /** Inner space: `sm` for compact items, `md` (the default) for cards, `lg` for a page's main panel. */
  padding?: "none" | "sm" | "md" | "lg";
  /**
   * Level 2 of the visual system: the Chorus 2px ink frame and hard offset shadow. At most one per view, for the
   * headline result or a hero empty state (docs/design/visual-system.md).
   */
  featured?: boolean;
  /** A card that opens something (a persona, a scorecard): its shadow deepens under the pointer. */
  lift?: boolean;
}

/**
 * A card, level 1 of the visual system: white, a quiet edge and a soft shadow. Every group of content on a page sits in
 * one; cards do not nest. `featured` lifts the one surface a view leads with to level 2.
 */
export function Panel({ as = "div", className, padding = "md", featured, lift, ...rest }: PanelProps) {
  return createElement(as, {
    ...rest,
    className: cx("l-panel", className),
    "data-padding": padding,
    "data-featured": featured ? "" : undefined,
    "data-lift": lift ? "" : undefined,
  });
}

export interface RowsProps extends Omit<HTMLAttributes<HTMLElement>, "className"> {
  as?: "ul" | "ol" | "div";
  className?: string;
  children?: ReactNode;
  /** The space above and below each row's content. */
  padding?: "xs" | "sm" | "md";
  /** A rule above the first row too, when the list does not follow a heading's rule. */
  ruledTop?: boolean;
  /** The first number of an ordered list (`as="ol"`). */
  start?: number;
}

/**
 * Rows divided by hairlines: mentions, related items, dates. Each child is one row; give list items
 * (`<li>`) when `as` is a list.
 */
export function Rows({ as = "ul", className, padding = "sm", ruledTop, ...rest }: RowsProps) {
  return createElement(as, {
    ...rest,
    className: cx("l-rows", className),
    "data-padding": padding,
    "data-ruled-top": ruledTop ? "" : undefined,
  });
}
