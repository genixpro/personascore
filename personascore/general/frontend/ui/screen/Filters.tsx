/**
 * Filters: the one row of filters a screen may set on the page itself, directly above the cards it filters
 * (docs/design/visual-system.md, "The screen frame"). Search, segmented and select controls share the 38px height,
 * so they line up along their bottom edge. The design audit treats this row as page frame, not as content left
 * outside a card.
 */
import type { HTMLAttributes, ReactNode } from "react";
import "./Filters.css";

export interface FiltersProps extends Omit<HTMLAttributes<HTMLDivElement>, "className" | "role"> {
  /** What the filters narrow, for assistive technology: "Filter personas". */
  "aria-label": string;
  children: ReactNode;
}

/** A labelled row of filter controls on the page. */
export function Filters({ children, ...rest }: FiltersProps) {
  return (
    <div {...rest} role="group" className="l-filters">
      {children}
    </div>
  );
}
