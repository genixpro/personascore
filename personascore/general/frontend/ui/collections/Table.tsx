/** The kit's Table. The row and cell parts are React Aria's own, re-exported so pages import only from the kit. */
import { Table as AriaTable, type TableProps } from "react-aria-components";
import "./Table.css";

export { Cell, Column, Row, TableBody, TableHeader } from "react-aria-components";

/**
 * A table people work through by keyboard: one tab stop, arrow keys between rows and cells, Enter
 * on a row runs its action. Buttons and links inside cells stay reachable. Needs an `aria-label`.
 * Pass `className="table table-compact"` and the like to add to the standard look.
 */
export function Table({ className, ...props }: TableProps) {
  // A caller's class replaces the standard look, for a table that draws its own.
  return <AriaTable {...props} className={className ?? "table"} />;
}
