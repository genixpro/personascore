/**
 * Nested choices: stacked rows, each a choice that opens a checklist of the finer choices it is made of, for picking
 * several things from a short set with parts (what to score: each template and the pages it covers).
 *
 * The value is the list of chosen parts. A row is on while any of its parts is chosen; ticking a row chooses all of
 * its parts that can be chosen and opens it, unticking it clears them and closes it, and a row with some of its
 * parts chosen shows a dash (indeterminate) and a count. A part that cannot be chosen yet is listed, unticked and
 * disabled, with a tag ("Coming soon"). Built from React Aria's CheckboxField and CheckboxButton, so every row and
 * part is announced as a checkbox, Space toggles the focused one and Tab moves between them; each row's parts are a
 * group named after the row.
 */
import { useId, type ReactNode } from "react";
import { CheckboxButton, CheckboxField } from "react-aria-components";
import { cx } from "@/general/frontend/ui/classes";
import "./fields.css";
import "./NestedChoices.css";

/** One finer choice inside a row. */
export interface NestedPart {
  value: string;
  title: ReactNode;
  description?: ReactNode;
  /** False for a part that cannot be chosen yet: shown disabled with `tag`. */
  available?: boolean;
  /** A short word or two after the title, such as "Coming soon". */
  tag?: ReactNode;
  /** A small glyph drawn between the box and the title, in the text colour. */
  icon?: ReactNode;
}

/** One row: a choice with an icon, a title, a line, and its parts. */
export interface NestedRow {
  value: string;
  title: string;
  description?: ReactNode;
  icon?: ReactNode;
  parts: NestedPart[];
}

export interface NestedChoicesProps {
  /** The visible label of the whole set; it also names it for screen readers. */
  label: ReactNode;
  /** A line under the label: what choosing does. */
  description?: ReactNode;
  rows: NestedRow[];
  /** The chosen parts' values. */
  value: string[];
  /** Called with the chosen parts, in the rows' order. */
  onChange: (value: string[]) => void;
  /** Shown under the rows, and marks the set invalid, while set (e.g. "Choose at least one page."). */
  errorMessage?: string;
  /** Controls that act on the whole set, such as "Select all", shown on the label's line. */
  actions?: ReactNode;
  isDisabled?: boolean;
  className?: string;
}

/** The rows, one under another, each opening its parts while it is on. */
export function NestedChoices({
  label,
  description,
  rows,
  value,
  onChange,
  errorMessage,
  actions,
  isDisabled,
  className,
}: NestedChoicesProps) {
  const labelId = useId();
  const descId = useId();
  const errorId = useId();
  const chosen = new Set(value);
  // Every change is reported in the rows' order, so the value never depends on the order things were clicked.
  const order = rows.flatMap((r) => r.parts.map((p) => p.value));
  const emit = (next: Set<string>) => onChange(order.filter((v) => next.has(v)));

  return (
    <div
      role="group"
      aria-labelledby={labelId}
      // The error is part of the group's description and announced as an alert; a group cannot carry aria-invalid,
      // so `data-invalid` only drives the frame's weight.
      aria-describedby={[description ? descId : "", errorMessage ? errorId : ""].join(" ").trim() || undefined}
      className={cx("field nested-choices", className)}
      data-invalid={errorMessage ? true : undefined}
    >
      <div className="nested-head">
        <span id={labelId} className="field-label">
          {label}
        </span>
        {actions && <div className="nested-actions">{actions}</div>}
      </div>
      {description && (
        <span id={descId} className="field-desc">
          {description}
        </span>
      )}
      <ul className="nested-rows">
        {rows.map((row) => (
          <Row key={row.value} row={row} chosen={chosen} emit={emit} isDisabled={isDisabled} />
        ))}
      </ul>
      {errorMessage && (
        <span id={errorId} className="field-error" role="alert">
          {errorMessage}
        </span>
      )}
    </div>
  );
}

/** One row: its own checkbox (on, off, or partly on) and, while on, the checklist of its parts. */
function Row({
  row,
  chosen,
  emit,
  isDisabled,
}: {
  row: NestedRow;
  chosen: Set<string>;
  emit: (next: Set<string>) => void;
  isDisabled?: boolean;
}) {
  const partsId = useId();
  // Only parts that can be chosen count towards "on" and the count: a coming-soon part is never chosen.
  const open = row.parts.filter((p) => p.available !== false);
  const on = open.filter((p) => chosen.has(p.value)).length;
  const isOn = on > 0;
  // Turning a row on chooses all of its parts (the default), off clears them; a partly-on row turns fully on, as a
  // tri-state checkbox does, so a second press turns it off.
  const toggleRow = () => {
    const next = new Set(chosen);
    for (const p of open) {
      if (on === open.length) next.delete(p.value);
      else next.add(p.value);
    }
    emit(next);
  };
  // A part toggles on its own; when the last one goes, the row is off and closes, since it reads from the parts.
  const togglePart = (value: string, selected: boolean) => {
    const next = new Set(chosen);
    if (selected) next.add(value);
    else next.delete(value);
    emit(next);
  };
  return (
    <li className="nested-row" data-on={isOn || undefined}>
      <CheckboxField
        className="check-field"
        isSelected={on === open.length && on > 0}
        isIndeterminate={isOn && on < open.length}
        onChange={toggleRow}
        isDisabled={Boolean(isDisabled) || open.length === 0}
        aria-controls={partsId}
      >
        <CheckboxButton className="nested-row-head">
          {row.icon && <span className="nested-icon">{row.icon}</span>}
          <span className="nested-title">{row.title}</span>
          {row.description && <span className="nested-desc">{row.description}</span>}
          {/* The count says how much of the row is on; hidden while it is off, when it would only say "0". */}
          <span className="nested-count" aria-hidden={!isOn || undefined}>
            {isOn ? `${on} of ${open.length}` : ""}
          </span>
          <Mark />
        </CheckboxButton>
      </CheckboxField>
      {/* The parts are always rendered so the row can animate open, but hidden from everyone while it is closed. */}
      {/* The group role goes on this wrapper, not on the list: a list given another role stops being a list, and its
          items would then be list items outside any list (axe: listitem). */}
      <div className="nested-parts" id={partsId} hidden={!isOn} role="group" aria-label={`${row.title}: parts`}>
        <ul className="nested-part-list">
          {row.parts.map((p) => (
            <li key={p.value}>
              <CheckboxField
                className="check-field"
                isSelected={chosen.has(p.value)}
                onChange={(selected) => togglePart(p.value, selected)}
                isDisabled={Boolean(isDisabled) || p.available === false}
              >
                {/* Glyph, words, then the box at the line's end, as on the rows: a box right beside the glyph
                    read as two marks of the same weight competing for one line. */}
                <CheckboxButton className="nested-part">
                  {p.icon && <span className="nested-part-icon">{p.icon}</span>}
                  <span className="nested-part-text">
                    <span className="nested-part-title">
                      {p.title}
                      {p.tag && <span className="nested-tag">{p.tag}</span>}
                    </span>
                    {p.description && <span className="nested-part-desc">{p.description}</span>}
                  </span>
                  <Mark small />
                </CheckboxButton>
              </CheckboxField>
            </li>
          ))}
        </ul>
      </div>
    </li>
  );
}

/** The drawn box: a tick when chosen, a dash when partly chosen. Drawn by the kit so it follows the theme. */
function Mark({ small }: { small?: boolean }) {
  return (
    <span className={small ? "nested-mark nested-mark-sm" : "nested-mark"} aria-hidden="true">
      <svg viewBox="0 0 16 16">
        <path className="nested-tick" d="M3.5 8.5 6.5 11.5 12.5 4.5" />
        <path className="nested-dash" d="M4 8h8" />
      </svg>
    </span>
  );
}
