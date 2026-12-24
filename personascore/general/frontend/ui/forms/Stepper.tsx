/**
 * A small whole number with a button either side: scores from a model, criteria in a request. Use it where people
 * nudge a number and watch what changes. The number can also be typed, and the arrow keys move it.
 *
 * Built from React Aria's NumberField, which holds the value to its range and names the buttons after the label.
 */
import { Button, Group, Input, NumberField } from "react-aria-components";
import "./Stepper.css";

export interface StepperProps {
  /** What is being counted. It names the field and its buttons, and is not drawn: the number's place says it. */
  label: string;
  value: number;
  min: number;
  max: number;
  onChange: (value: number) => void;
}

/** The number between its two buttons. */
export function Stepper({ label, value, min, max, onChange }: StepperProps) {
  return (
    <NumberField
      aria-label={label}
      className="stepper"
      value={value}
      minValue={min}
      maxValue={max}
      onChange={(next) => {
        // A cleared field reports NaN; the last number stands.
        onChange(Number.isNaN(next) ? value : next);
      }}
    >
      <Group className="stepper-group">
        <Button slot="decrement" className="stepper-button">
          −
        </Button>
        <Input className="stepper-input" />
        <Button slot="increment" className="stepper-button">
          +
        </Button>
      </Group>
    </NumberField>
  );
}
