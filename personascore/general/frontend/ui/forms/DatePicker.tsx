/** The kit's DatePicker, which keeps dates as `YYYY-MM-DD` strings at its edges (CONVENTIONS.md's date format). */
import { parseDate } from "@internationalized/date";
import type { ReactNode } from "react";
import {
  Button as AriaButton,
  Calendar,
  CalendarCell,
  CalendarGrid,
  DateInput,
  DatePicker as AriaDatePicker,
  DateSegment,
  Dialog,
  FieldError,
  Group,
  Heading,
  Label,
  Popover,
  Text,
} from "react-aria-components";
import { cx } from "@/general/frontend/ui/classes";
import "./fields.css";
import "./DatePicker.css";

/** Reads a `YYYY-MM-DD` string; anything else counts as no date. */
function toCalendarDate(value: string | null | undefined) {
  if (!value) return null;
  // parseDate throws on a string that is not an ISO date; a bad stored value then shows as an empty field rather
  // than crashing the form.
  try {
    return parseDate(value);
  } catch {
    return null;
  }
}

export interface DatePickerProps {
  label: ReactNode;
  description?: ReactNode;
  /** The date as `YYYY-MM-DD`, or null for none. */
  value: string | null;
  onChange: (value: string | null) => void;
  isRequired?: boolean;
  className?: string;
}

/**
 * A date typed segment by segment (day, month, year in the reader's order) or picked from a
 * calendar. Values in and out are plain `YYYY-MM-DD` strings, as the API uses.
 */
export function DatePicker({ label, description, value, onChange, isRequired, className }: DatePickerProps) {
  return (
    <AriaDatePicker
      className={cx("field field-date", className)}
      // A CalendarDate has no time or time zone, so a date never shifts a day across zones. Its toString() is ISO
      // `YYYY-MM-DD`.
      value={toCalendarDate(value)}
      onChange={(d) => onChange(d ? d.toString() : null)}
      isRequired={isRequired}
      // Day segments only: the value is a calendar date and never carries a time.
      granularity="day"
    >
      <Label className="field-label">{label}</Label>
      <Group className="field-box date-box">
        {/* Segment order and separators follow the locale from AppProviders (en-GB: day, month, year). */}
        <DateInput className="date-input">
          {(segment) => <DateSegment segment={segment} className="date-segment" />}
        </DateInput>
        <AriaButton className="date-open" aria-label="Open calendar">
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <rect x="2.5" y="3.5" width="11" height="10" rx="1" />
            <path d="M2.5 6.5h11M5.5 2v3M10.5 2v3" />
          </svg>
        </AriaButton>
      </Group>
      {description && (
        <Text slot="description" className="field-desc">
          {description}
        </Text>
      )}
      <FieldError className="field-error" />
      <Popover className="popover date-popover" offset={4}>
        <Dialog className="date-dialog" aria-label="Choose a date">
          <Calendar className="calendar">
            <header className="calendar-head">
              <AriaButton slot="previous" className="btn btn-sec btn-sm btn-icon" aria-label="Previous month">
                ‹
              </AriaButton>
              {/* Left empty: inside a Calendar, React Aria fills the heading with the visible month and year. */}
              <Heading className="calendar-title" />
              <AriaButton slot="next" className="btn btn-sec btn-sm btn-icon" aria-label="Next month">
                ›
              </AriaButton>
            </header>
            <CalendarGrid className="calendar-grid">
              {(date) => <CalendarCell date={date} className="calendar-cell" />}
            </CalendarGrid>
          </Calendar>
        </Dialog>
      </Popover>
    </AriaDatePicker>
  );
}
