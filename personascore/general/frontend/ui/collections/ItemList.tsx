/**
 * ItemList: the things a workspace manages (API keys, members, invitations, agent connections), one row each, in a
 * card.
 *
 * Each row has the same parts in the same places: an optional lead (an avatar or glyph), the title with its status
 * beside it, a line of details, and the row's actions at the end. Screens that built these from loose text and
 * buttons each looked different and lay flat on the page; this keeps them alike and on a card.
 */
import type { HTMLAttributes, ReactNode } from "react";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import "./ItemList.css";

export interface ItemListProps extends Omit<HTMLAttributes<HTMLUListElement>, "className"> {
  /** Name the list (`aria-label`) when no heading names it. */
  "aria-label"?: string;
  /** Items. For an empty list show the kit's Empty instead of an ItemList. */
  children: ReactNode;
}

/** A card holding a list of items, divided by hairlines that run edge to edge. */
export function ItemList({ children, ...rest }: ItemListProps) {
  return (
    <Panel padding="none">
      <ul {...rest} className="l-items">
        {children}
      </ul>
    </Panel>
  );
}

export interface ItemProps {
  /** What the item is called: a key's or member's name. */
  title: ReactNode;
  /** A chip or status mark beside the title: "Owner", "Revoked", "Expires soon". */
  status?: ReactNode;
  /** Details on one or two lines in muted type: identifiers, dates, scopes. Facts work well here. */
  meta?: ReactNode;
  /** An avatar or glyph before the title. */
  lead?: ReactNode;
  /** The item's own actions, at the end of the row: quiet or small buttons, or a Menu for more than two. */
  actions?: ReactNode;
  /** The row's RowMenu. It stays at the end of the row on a phone, where `actions` wrap under the text. */
  menu?: ReactNode;
  /** Anything that opens under the row, such as an inline confirmation or a new secret to copy. */
  children?: ReactNode;
}

/** One row of an ItemList. */
export function Item({ title, status, meta, lead, actions, menu, children }: ItemProps) {
  return (
    <li className="l-item">
      <div className="l-item-line">
        <div className="l-item-row">
          {lead && <div className="l-item-lead">{lead}</div>}
          <div className="l-item-body">
            <div className="l-item-title">
              <span>{title}</span>
              {status}
            </div>
            {meta && <div className="l-item-meta">{meta}</div>}
          </div>
          {actions && <div className="l-item-actions">{actions}</div>}
        </div>
        {menu && <div className="l-item-menu">{menu}</div>}
      </div>
      {children}
    </li>
  );
}
