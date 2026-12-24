/**
 * The way to add another item to a collection a screen lists (personas, scorecards): a dashed outline that leads
 * the grid in the shape of a card, or the list as its first row, so it reads as the empty place the new item will
 * fill. It replaces a "New …" button in the screen header (user decision, 2026-12-10); an empty collection has no
 * items to sit among, so there the screen's `Empty` state carries the action instead.
 *
 * It is a list item holding one link, or one button when adding happens in a dialog. It goes straight inside the
 * collection's `Grid as="ul"`, `Rows as="ul"` or `ItemList`, ahead of the items. The label says what is added ("New scorecard"); the plus is decoration.
 */
import type { ReactNode } from "react";
import { Button as AriaButton } from "react-aria-components";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import { Link } from "./Link";
import type { CollectionView } from "./ViewSwitch";
import "./AddTile.css";

interface TileProps {
  /** The layout of the collection it leads: a card-shaped cell in the grid, a row in the list, a bar over a stack of cards. */
  view: CollectionView | "stack";
  /** What is added, as an action: "New scorecard". */
  children: ReactNode;
}

/** Adding starts at an address (usually a wizard's first step) or, for a short form, in a dialog `onPress` opens. */
export type AddTileProps = TileProps & ({ href: string; onPress?: never } | { onPress: () => void; href?: never });

/** The dashed first item of a collection, which opens the flow that adds to it. */
export function AddTile({ view, href, onPress, children }: AddTileProps) {
  const content = (
    <>
      <span className="add-tile-mark">
        <UiGlyph name="plus" />
      </span>
      {children}
    </>
  );
  return (
    <li className="add-tile" data-view={view}>
      {href === undefined ? (
        <AriaButton onPress={onPress} className="add-tile-link">
          {content}
        </AriaButton>
      ) : (
        <Link href={href} className="add-tile-link">
          {content}
        </Link>
      )}
    </li>
  );
}
