/** The kit's toggle buttons: one ToggleButton on its own (an on/off switch), or several in a Segmented choice. */
import {
  ToggleButton as AriaToggleButton,
  ToggleButtonGroup as AriaToggleButtonGroup,
  type Key,
  type ToggleButtonGroupProps as AriaToggleButtonGroupProps,
  type ToggleButtonProps as AriaToggleButtonProps,
} from "react-aria-components";
import { withClass } from "@/general/frontend/ui/classes";
import "./Button.css";
import "./ToggleButton.css";

export interface ToggleButtonProps extends AriaToggleButtonProps {
  /** `seg` is a framed option in a Segmented group; `link` reads as a text link. */
  look?: "seg" | "link";
}

/** A button that stays pressed (`aria-pressed`, or a radio inside Segmented). Selected state is `[data-selected]`. */
export function ToggleButton({ look = "seg", className, ...props }: ToggleButtonProps) {
  return <AriaToggleButton {...props} className={withClass(look === "link" ? "btn-link" : "seg", className)} />;
}

export interface SegmentedProps extends Omit<
  AriaToggleButtonGroupProps,
  "selectionMode" | "selectedKeys" | "onSelectionChange"
> {
  /** The chosen option, or null when none is (only possible with `allowsEmpty`). */
  value: Key | null;
  onChange: (value: Key | null) => void;
  /** Pressing the chosen option again clears the choice. */
  allowsEmpty?: boolean;
}

/** One choice from a few options, shown as buttons side by side. Arrow keys move between them. */
export function Segmented({ value, onChange, allowsEmpty = false, className, ...props }: SegmentedProps) {
  return (
    <AriaToggleButtonGroup
      {...props}
      className={withClass("segmented", className)}
      // React Aria models a group's selection as a Set of keys; this component narrows it to one value or null.
      selectionMode="single"
      disallowEmptySelection={!allowsEmpty}
      selectedKeys={value === null ? [] : [value]}
      onSelectionChange={(keys) => onChange([...keys][0] ?? null)}
    />
  );
}
