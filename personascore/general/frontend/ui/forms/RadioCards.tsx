/**
 * Radio cards: one choice from a few, each a card with a short label and a line saying what it means (a persona's
 * part in buying, or how much weight it carries). Use it where the options need explaining; a Select suits a long
 * list of self-explanatory ones.
 *
 * Built from React Aria's RadioGroup, RadioField and RadioButton, so the cards are one radio group: Tab lands on the
 * chosen card (or the first), the arrow keys move the choice, and each card is a radio named by its label and
 * described by its line. The value is controlled; `errorMessage` marks the group invalid and shows under the cards.
 */
import { useId, type ReactNode } from "react";
import { FieldError, Label, RadioButton, RadioField, RadioGroup, Text } from "react-aria-components";
import { cx } from "@/general/frontend/ui/classes";
import "./fields.css";
import "./RadioCards.css";

/** One card. */
export interface RadioCardOption {
  value: string;
  label: string;
  /** A line under the label: what choosing it means. */
  description?: ReactNode;
  isDisabled?: boolean;
}

export interface RadioCardsProps {
  /** The visible label of the group; it also names it for screen readers. */
  label: ReactNode;
  /** A line under the label. */
  description?: ReactNode;
  options: RadioCardOption[];
  /** The chosen card's value, or null before one is chosen. */
  value: string | null;
  onChange: (value: string) => void;
  /** The group needs a choice: announced as required. Show `errorMessage` when it is missing. */
  isRequired?: boolean;
  /** Shown under the cards, and marks the group invalid, while set. */
  errorMessage?: string;
  isDisabled?: boolean;
  className?: string;
}

/** The cards, side by side while there is room and stacked on a phone. */
export function RadioCards({
  label,
  description,
  options,
  value,
  onChange,
  isRequired,
  errorMessage,
  isDisabled,
  className,
}: RadioCardsProps) {
  return (
    <RadioGroup
      className={cx("field radio-cards", className)}
      value={value}
      onChange={onChange}
      isRequired={isRequired}
      isDisabled={isDisabled}
      // The caller decides when the choice is wrong (on submit, usually), so validation is reported through ARIA
      // only, never by the browser's own bubble, and the error shown is exactly the caller's.
      validationBehavior="aria"
      isInvalid={Boolean(errorMessage)}
    >
      <Label className="field-label">{label}</Label>
      {description && (
        <Text slot="description" className="field-desc">
          {description}
        </Text>
      )}
      <div className="radio-card-list">
        {options.map((o) => (
          <Card key={o.value} option={o} />
        ))}
      </div>
      <FieldError className="field-error">{errorMessage}</FieldError>
    </RadioGroup>
  );
}

/** One card: the drawn dot, the label, and its line, all one click target. */
function Card({ option }: { option: RadioCardOption }) {
  const labelId = useId();
  const descId = useId();
  return (
    <RadioField
      className="radio-card-field"
      value={option.value}
      isDisabled={option.isDisabled}
      // The label element wraps both lines, so the name is pointed at the first and the second describes it.
      aria-labelledby={labelId}
      aria-describedby={option.description ? descId : undefined}
    >
      <RadioButton className="radio-card">
        <span className="radio-dot" aria-hidden="true" />
        <span className="radio-card-text">
          <span id={labelId} className="radio-card-label">
            {option.label}
          </span>
          {option.description && (
            <span id={descId} className="radio-card-desc">
              {option.description}
            </span>
          )}
        </span>
      </RadioButton>
    </RadioField>
  );
}
