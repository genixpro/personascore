/**
 * The header at the top of every screen. It decides the header's layout, so screens fill named slots rather than
 * compose their own: the trail back, the title, and the actions in one order (docs/design/visual-system.md#the-screen-header).
 */
import { useEffect, type ReactNode } from "react";
import { Link } from "@/general/frontend/ui/controls/Link";
import { PRODUCT_NAME } from "@/general/frontend/product";
import "./screen.css";

/** One screen above this one in the trail: named as that screen's own title, linking to it. */
export interface Crumb {
  /** The screen's own title ("Personas", "Scoring", a scorecard's name). */
  label: string;
  href: string;
  /** Run as the link is followed, such as clearing a stored return address. */
  onPress?: () => void;
}

export interface ScreenHeaderProps {
  /** The page heading: the screen's name ("Projects"), or on one item's page the item's own name. */
  title: string;
  /** Visual heading when a persona name carries its persistent identity. */
  titleContent?: ReactNode;
  /** For one item's page: the kind of thing it is ("Project"), as the line above its name. */
  label?: string;
  /** One plain sentence under the heading of a list page, for readers who don't know the term. */
  explain?: string;
  /** The project (or other context) named in the browser tab after the screen. */
  context?: string;
  /** A line under the explanation that is about this page's content, such as a count. */
  children?: ReactNode;
  /**
   * The screens above this one, outermost first. Every screen reached from another screen has one; the way back is
   * never an action or a link on the page.
   */
  trail?: Crumb[];
  /** A ViewSwitch, first in the action row. */
  view?: ReactNode;
  /** Up to three secondary buttons (`Button`, or `Link button="sec"`) at the default size. */
  secondary?: ReactNode;
  /** The screen's one primary action (`variant="pri"`), at the far end of the row. */
  primary?: ReactNode;
}

/**
 * The top of every screen: the trail back, its name as the page heading, an optional one-line plain explanation,
 * the actions, and the browser tab title. On an item's page, pass the item's name as `title` and the kind of thing
 * it is as `label`. Put page-wide counts or freshness information in children.
 */
export function ScreenHeader({
  title,
  titleContent,
  label,
  explain,
  context,
  children,
  trail,
  view,
  secondary,
  primary,
}: ScreenHeaderProps) {
  useEffect(() => {
    // Most specific first: "Acme launch · Project · Persona Score". Missing parts (no label, no context) are dropped
    // rather than leaving an empty segment.
    document.title = [title, label, context, PRODUCT_NAME].filter(Boolean).join(" · ");
  }, [title, label, context]);
  // A slot given `false` (a condition that did not hold) is as empty as one left out.
  const hasActions = [view, secondary, primary].some((slot) => slot !== undefined && slot !== null && slot !== false);
  return (
    <div className="page-head screen-head">
      <div>
        {trail && trail.length > 0 && (
          <nav aria-label="Breadcrumb" className="screen-trail">
            {/* An ordered list, so assistive technology reads the trail as steps from the outermost screen in. */}
            <ol>
              {trail.map((crumb) => (
                // Two crumbs never lead to the same screen, but a label and address together are certainly distinct.
                <li key={`${crumb.href} ${crumb.label}`}>
                  <Link href={crumb.href} onPress={crumb.onPress}>
                    {crumb.label}
                  </Link>
                </li>
              ))}
            </ol>
          </nav>
        )}
        {/* An item page is headed by the item, with the kind of thing it is as the line above it. */}
        {label && <p className="label">{label}</p>}
        <h1>{titleContent ?? title}</h1>
        {explain && <p className="screen-explain">{explain}</p>}
        {children}
      </div>
      {hasActions && (
        // The order is the header's, not the screen's: view, secondaries, then the primary at the far end. Each slot
        // is a box of its own so the audit can tell which slot a button is in, but lays out as part of the row.
        <div className="screen-actions">
          {view && <div className="screen-view">{view}</div>}
          {secondary && <div className="screen-secondary">{secondary}</div>}
          {primary && <div className="screen-primary">{primary}</div>}
        </div>
      )}
    </div>
  );
}
