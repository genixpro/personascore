/** The kit's Toolbar, used for the controls above a viewer (see Toolbar.css). */
import { Toolbar as AriaToolbar, type ToolbarProps } from "react-aria-components";
import { withClass } from "@/general/frontend/ui/classes";
import "./Toolbar.css";

/** A row of controls that is one tab stop; arrow keys move between them. Needs an `aria-label`. */
export function Toolbar({ className, ...props }: ToolbarProps) {
  return <AriaToolbar {...props} className={withClass("viewer-bar", className)} />;
}
