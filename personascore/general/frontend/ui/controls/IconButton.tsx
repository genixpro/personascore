/**
 * The kit's glyph-only controls: IconButton for an action on this page, IconLink for a destination. Each is drawn
 * as one glyph in a round target, so a row of them reads at a glance, and each is still named in words: `label`
 * is the accessible name and is shown as a tooltip on hover and on keyboard focus.
 */
import type { Ref } from "react";
import {
  Button as AriaButton,
  Link as AriaLink,
  type ButtonProps as AriaButtonProps,
  type LinkProps as AriaLinkProps,
} from "react-aria-components";
import { withClass } from "@/general/frontend/ui/classes";
import { UiGlyph, type UiGlyphName } from "@/general/frontend/ui/display/UiGlyph";
import { buttonClass } from "./Button";
import { Hint } from "./Tooltip";
import "./Button.css";
import "./IconButton.css";

interface Named {
  /** What the control draws. Choose the glyph people already know for the action: a bin removes, a pencil edits. */
  glyph: UiGlyphName;
  /**
   * What the control does, in words, naming the thing it acts on when there are several on the screen
   * ("Remove Dana", not "Remove"). Read by assistive technology and shown as the tooltip.
   */
  label: string;
  /**
   * Draw the secondary button's frame around the glyph, for one that stands in a row of framed buttons (a screen
   * header's actions, a form's footer). Without it the glyph has no frame until the pointer is on it.
   */
  framed?: boolean;
}

/** A framed glyph is a secondary button with the glyph as its label; an unframed one is the round quiet target. */
const look = (framed?: boolean) => (framed ? `${buttonClass("sec", undefined, true)} icon-btn-framed` : "icon-btn");

export interface IconButtonProps extends Omit<AriaButtonProps, "children" | "aria-label">, Named {
  /**
   * Leave the tooltip off for a button that is given focus by script, such as a panel's close: the tip would open
   * with the panel and take the first Escape meant to close it. The label still names the button.
   */
  tooltip?: boolean;
  /** A plain prop in React 19 (no forwardRef needed); used to hand focus back to a button. */
  ref?: Ref<HTMLButtonElement>;
}

/** An action drawn as a glyph alone, for a repeated or familiar action such as removing a row. */
export function IconButton({ glyph, label, framed, tooltip = true, className, ...props }: IconButtonProps) {
  const button = (
    <AriaButton {...props} aria-label={label} className={withClass(look(framed), className)}>
      <UiGlyph name={glyph} />
    </AriaButton>
  );
  return tooltip ? <Hint text={label}>{button}</Hint> : button;
}

export interface IconLinkProps extends Omit<AriaLinkProps, "children" | "aria-label">, Named {}

/** A destination drawn as a glyph alone, such as the pencil that opens a step for editing. */
export function IconLink({ glyph, label, framed, className, ...props }: IconLinkProps) {
  return (
    <Hint text={label}>
      <AriaLink {...props} aria-label={label} className={withClass(look(framed), className)}>
        <UiGlyph name={glyph} />
      </AriaLink>
    </Hint>
  );
}
