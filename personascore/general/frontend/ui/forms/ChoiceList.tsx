/**
 * Choice list: a labelled checklist of a few things to include, each row with a short name and a line saying what it
 * means (the sections a persona's research covers). A row can be locked: always chosen, shown checked and disabled,
 * with the reason it cannot be left out.
 *
 * Each row is the kit's Checkbox with its `description`, so the box, hover, focus and disabled looks are the same as
 * every other checkbox, and each is announced by its name and described by its line (and a locked row's reason).
 * For rows that open a checklist of finer parts, use NestedChoices instead.
 *
 * The value is controlled. A locked row's value is always part of what `onChange` reports, even when the value
 * passed in leaves it out, so the caller never has to remember to add it; values are reported in the rows' order.
 */
import { useId, type ReactNode } from "react";
import { cx } from "@/general/frontend/ui/classes";
import { Checkbox } from "./fields";
import "./fields.css";
import "./ChoiceList.css";

/** One row of a ChoiceList. */
export interface ChoiceRow {
  value: string;
  label: string;
  /** A line under the label: what choosing the row means. */
  description?: ReactNode;
  /**
   * Content drawn before the label, inside the row's click target (a chip that identifies the row). It is not part
   * of the row's name, so it must not stand in for the label, and it must hold nothing interactive.
   */
  leading?: ReactNode;
  /** Set to the reason the row cannot be left out ("Every persona needs it."): it is then checked and disabled. */
  locked?: ReactNode;
  /** A row that cannot be chosen at all, shown unchecked and disabled. */
  isDisabled?: boolean;
}

export interface ChoiceListProps {
  /** The visible label of the whole list; it also names the group for screen readers. */
  label: ReactNode;
  /** A line under the label. */
  description?: ReactNode;
  rows: ChoiceRow[];
  /** The chosen rows' values. Locked rows count as chosen whether or not they are here. */
  value: string[];
  /** Called with the chosen values, locked rows included, in the rows' order. */
  onChange: (value: string[]) => void;
  /** Shown under the rows, and marks the list invalid, while set (e.g. "Choose at least one section."). */
  errorMessage?: string;
  isDisabled?: boolean;
  className?: string;
}

/** Whether a row is locked on: it has a reason. */
function isLocked(row: ChoiceRow): boolean {
  return row.locked !== undefined && row.locked !== null && row.locked !== false;
}

/** The rows, one under another, each a checkbox with its line. */
export function ChoiceList({
  label,
  description,
  rows,
  value,
  onChange,
  errorMessage,
  isDisabled,
  className,
}: ChoiceListProps) {
  const labelId = useId();
  const descId = useId();
  const errorId = useId();
  const reasonPrefix = useId();
  // Locked rows are chosen whatever the value says, and every change is reported in the rows' order, so the value
  // never depends on the order things were clicked.
  const chosen = new Set([...value, ...rows.filter(isLocked).map((r) => r.value)]);
  const toggle = (row: string, selected: boolean) => {
    const next = new Set(chosen);
    if (selected) next.add(row);
    else next.delete(row);
    onChange(rows.filter((r) => isLocked(r) || next.has(r.value)).map((r) => r.value));
  };

  return (
    <div
      role="group"
      aria-labelledby={labelId}
      // A group cannot carry aria-invalid, so the error is part of its description and announced as an alert, and
      // data-invalid only drives the heavier frames (as on NestedChoices).
      aria-describedby={[description ? descId : "", errorMessage ? errorId : ""].join(" ").trim() || undefined}
      className={cx("field choice-list", className)}
      data-invalid={errorMessage ? true : undefined}
    >
      <span id={labelId} className="field-label">
        {label}
      </span>
      {description && (
        <span id={descId} className="field-desc">
          {description}
        </span>
      )}
      <ul className="choice-rows">
        {rows.map((row) => {
          const reasonId = `${reasonPrefix}-${row.value}`;
          return (
            <li key={row.value} className="choice-row" data-locked={isLocked(row) || undefined}>
              <Checkbox
                className="choice-check"
                description={row.description}
                leading={row.leading}
                isSelected={chosen.has(row.value)}
                isDisabled={Boolean(isDisabled) || isLocked(row) || Boolean(row.isDisabled)}
                onChange={(selected) => toggle(row.value, selected)}
                aria-describedby={isLocked(row) ? reasonId : undefined}
              >
                {row.label}
              </Checkbox>
              {/* Outside the label, so it reads as a note on the row rather than part of its name or line. */}
              {isLocked(row) && (
                <span id={reasonId} className="choice-reason">
                  {row.locked}
                </span>
              )}
            </li>
          );
        })}
      </ul>
      {errorMessage && (
        <span id={errorId} className="field-error" role="alert">
          {errorMessage}
        </span>
      )}
    </div>
  );
}
