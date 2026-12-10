/** The kit's tooltip, Hint. */
import type { DOMAttributes, ReactElement, ReactNode } from "react";
import { Focusable, Tooltip as AriaTooltip, TooltipTrigger } from "react-aria-components";
import "./Tooltip.css";

/**
 * A short explanation shown on hover and on keyboard focus. The child must be focusable: a kit
 * Button or Link, or an element that `Focusable` can make focusable (it gets a tab stop, so use
 * this for a few one-off labels, not for a tag repeated on every row).
 */
export function Hint({
  text,
  children,
  focusable = false,
}: {
  text: ReactNode;
  /** A kit Button or Link (React Aria wires the tooltip to it), or with `focusable`, a plain element. */
  children: ReactElement;
  focusable?: boolean;
}) {
  return (
    // Quicker than React Aria's defaults (1500 ms to open, 500 ms to close), while still long enough that a
    // pointer passing over does not flash the tooltip. Keyboard focus shows it at once regardless.
    <TooltipTrigger delay={400} closeDelay={100}>
      {focusable ? <Focusable>{children as ReactElement<DOMAttributes<HTMLElement>, string>}</Focusable> : children}
      <AriaTooltip className="tooltip" offset={6}>
        {text}
      </AriaTooltip>
    </TooltipTrigger>
  );
}
