/** The kit's Button: React Aria's button with the brand's variants. Links that look like buttons reuse buttonClass. */
import type { Ref } from "react";
import { Button as AriaButton, type ButtonProps as AriaButtonProps } from "react-aria-components";
import { cx, withClass } from "@/general/frontend/ui/classes";
import "./Button.css";

export type ButtonVariant = "pri" | "sec" | "quiet" | "danger" | "link" | "bare";

export interface ButtonProps extends AriaButtonProps {
  /**
   * `pri` is the screen's one main action, `sec` everything else, `quiet` a third action or a toolbar's, `danger`
   * the confirm of an irreversible action (in its dialog only), `link` reads as a text link, `bare` has no frame.
   */
  variant?: ButtonVariant;
  size?: "sm";
  /** A short mono label such as − or +. */
  icon?: boolean;
  /** A plain prop in React 19 (no forwardRef needed); used to hand focus back to a button. */
  ref?: Ref<HTMLButtonElement>;
}

/** The class names for a variant, shared with Link's `button` prop so a link and a button can look the same. */
export function buttonClass(variant: ButtonVariant = "sec", size?: "sm", icon?: boolean): string {
  // `link` and `bare` have no frame, so size and icon (which change padding) do not apply to them.
  if (variant === "link") return "btn-link";
  if (variant === "bare") return "btn-bare";
  return cx("btn", `btn-${variant}`, size && `btn-${size}`, icon && "btn-icon");
}

/** Every button in the app. Focus, hover, press and pending states come from React Aria. */
export function Button({ variant = "sec", size, icon, className, ...props }: ButtonProps) {
  return <AriaButton {...props} className={withClass(buttonClass(variant, size, icon), className)} />;
}
