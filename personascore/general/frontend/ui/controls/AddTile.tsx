/**
 * The way to add another item to a collection a screen lists (personas, scorecards): a dashed outline that leads
 * the grid in the shape of a card, or the list as its first row, so it reads as the empty place the new item will
 * fill. It replaces a "New …" button in the screen header (user decision, 2026-12-10); an empty collection has no
 * items to sit among, so there the screen's `Empty` state carries the action instead.
 *
 * It is a list item holding one link, so it goes straight inside the collection's `Grid as="ul"` or `Rows as="ul"`,
 * ahead of the items. The label says what is added ("New scorecard"); the plus is decoration.
 */
import type { ReactNode } from "react";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import { Link } from "./Link";
import type { CollectionView } from "./ViewSwitch";
import "./AddTile.css";

export interface AddTileProps {
  /** The layout of the collection it leads: a card-shaped cell in the grid, a row in the list. */
  view: CollectionView;
  /** Where adding starts, usually a wizard's first step. */
  href: string;
  /** What is added, as an action: "New scorecard". */
  children: ReactNode;
}

/** The dashed first item of a collection, which opens the flow that adds to it. */
export function AddTile({ view, href, children }: AddTileProps) {
  return (
    <li className="add-tile" data-view={view}>
      <Link href={href} className="add-tile-link">
        <span className="add-tile-mark">
          <UiGlyph name="plus" />
        </span>
        {children}
      </Link>
    </li>
  );
}
