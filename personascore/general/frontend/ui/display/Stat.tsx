/**
 * Stat: the one figure a screen is about (a workspace's credit balance, a project's spend), in a card.
 *
 * A heading that happens to contain a number ("0 scores available") reads as a title, not a figure, and leaves the
 * screen without anything to lead with. A Stat sets the figure large in the display face with its label above, an
 * optional note under it, and its actions beside it. As the view's featured surface (`featured`) it takes the
 * Chorus frame; there is at most one per view.
 */
import type { ReactNode } from "react";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import "./Stat.css";

export interface StatProps {
  /** What the figure counts: "Credits available". */
  label: ReactNode;
  /** The figure itself, formatted: "8", "$20.00". */
  value: ReactNode;
  /** One line of context under the figure. */
  note?: ReactNode;
  /** What to do about it, such as "Buy credits": beside the figure, under it on a narrow screen. */
  actions?: ReactNode;
  /** Level 2 of the visual system: the screen's one featured surface. */
  featured?: boolean;
}

/** A labelled headline figure in a card. */
export function Stat({ label, value, note, actions, featured }: StatProps) {
  return (
    <Panel padding="lg" featured={featured} className="stat">
      <div className="stat-body">
        <dl className="stat-figure">
          <dt>{label}</dt>
          <dd>{value}</dd>
        </dl>
        {note && <p className="stat-note">{note}</p>}
      </div>
      {actions && <div className="stat-actions">{actions}</div>}
    </Panel>
  );
}
