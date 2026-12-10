/** The kit's Disclosure: a section or inline detail the reader opens and closes. */
import type { ReactNode } from "react";
import {
  Button as AriaButton,
  Disclosure as AriaDisclosure,
  DisclosurePanel,
  Heading,
  type DisclosureProps as AriaDisclosureProps,
} from "react-aria-components";
import { cx, withClass } from "@/general/frontend/ui/classes";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import "./Disclosure.css";

/** Coordinates disclosures that also open from a summary elsewhere on the screen. */
export { DisclosureGroup } from "react-aria-components";

export interface DisclosureProps extends Omit<AriaDisclosureProps, "children"> {
  /** The trigger's text. */
  title: ReactNode;
  children: ReactNode;
  /** Wrap the trigger in a heading of this level, when the section is part of the page outline. */
  heading?: 2 | 3 | 4;
  /** `section` is a full-width row with a caret; `link` is an inline toggle led by a chevron. */
  look?: "section" | "link";
  triggerClassName?: string;
  panelClassName?: string;
}

/** A section that opens and closes. Its trigger is a button with `aria-expanded`. */
export function Disclosure({
  title,
  children,
  heading,
  look = "section",
  triggerClassName,
  panelClassName,
  className,
  ...props
}: DisclosureProps) {
  // slot="trigger" is how React Aria wires this button to the Disclosure (aria-expanded, aria-controls, toggling).
  const trigger = (
    <AriaButton
      slot="trigger"
      className={cx(look === "link" ? "disclosure-link" : "disclosure-trigger", triggerClassName)}
    >
      {look === "section" && <span className="disclosure-caret" aria-hidden="true" />}
      {look === "link" && <UiGlyph name="chevron-down" />}
      {title}
    </AriaButton>
  );
  return (
    <AriaDisclosure {...props} className={withClass("disclosure", className)}>
      {/* The button goes inside the heading, not around it: a heading's role would be lost inside a button. */}
      {heading ? (
        <Heading level={heading} className="disclosure-heading">
          {trigger}
        </Heading>
      ) : (
        trigger
      )}
      <DisclosurePanel className={cx("disclosure-panel", panelClassName)}>{children}</DisclosurePanel>
    </AriaDisclosure>
  );
}
