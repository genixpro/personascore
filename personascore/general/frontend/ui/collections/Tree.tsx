/** The kit's Tree and TreeNode: React Aria's tree with a drawn chevron and indentation by level (Tree.css). */
import type { ReactNode } from "react";
import {
  Button as AriaButton,
  Tree as AriaTree,
  TreeItem,
  TreeItemContent,
  type Key,
  type TreeItemProps,
  type TreeProps,
} from "react-aria-components";
import { withClass } from "@/general/frontend/ui/classes";
import "./Tree.css";

/**
 * An outline people move through by keyboard: arrow keys up and down, right to open or step in,
 * left to close or step out, Home and End. Buttons and links in a row stay reachable with Tab.
 */
export function Tree<T extends object>({ className, ...props }: TreeProps<T>) {
  return <AriaTree {...props} className={withClass("tree", className)} />;
}

export interface TreeNodeProps extends Omit<TreeItemProps, "children" | "textValue"> {
  id: Key;
  /** What a screen reader and type-ahead use for this row. */
  textValue: string;
  /** The row itself. */
  content: ReactNode;
  /** Nested rows. */
  children?: ReactNode;
}

/** One row of a Tree, with the open/close chevron drawn when it has children. */
export function TreeNode({ content, children, className, ...props }: TreeNodeProps) {
  return (
    <TreeItem {...props} className={withClass("tree-item", className)}>
      {/* A render function, because the chevron depends on the row's state, which React Aria supplies. */}
      <TreeItemContent>
        {({ hasChildItems, isExpanded }) => (
          <div className="tree-row">
            {hasChildItems ? (
              // slot="chevron" makes React Aria toggle the row with this button (arrow keys do the same).
              <AriaButton slot="chevron" className="tree-chevron">
                <span className={isExpanded ? "tree-caret tree-caret-open" : "tree-caret"} aria-hidden="true" />
              </AriaButton>
            ) : (
              // A dot in the chevron's column keeps leaf rows aligned with rows that have children.
              <span className="tree-leaf" aria-hidden="true" />
            )}
            <div className="tree-content">{content}</div>
          </div>
        )}
      </TreeItemContent>
      {/* Nested TreeNodes go outside TreeItemContent: React Aria builds the hierarchy from them. */}
      {children}
    </TreeItem>
  );
}
