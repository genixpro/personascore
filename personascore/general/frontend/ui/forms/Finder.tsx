/**
 * Finder: choosing one or several from more things than fit on a screen (a committee's members from hundreds of
 * personas). ChoiceList draws every row, which suits a few; this draws what is chosen and a page of what matches.
 *
 * From the top: the chosen items in the order they were chosen, each with a Remove button and the screen's own
 * control for it (a member's weight); a search box with the screen's filters beside it; how many items match; and
 * the matches a page at a time, each a checkbox (or a radio when one is chosen) that can open to its details.
 *
 * The chosen list does not depend on the search or the filters, so a choice is never hidden by them. The search is
 * the finder's own and matches an item's label and `keywords`; the screen's filters are a predicate and a slot, and
 * the screen keeps their state. The value is controlled and reported in the order chosen.
 */
import { useId, useState, type ReactNode } from "react";
import { RadioButton, RadioField, RadioGroup } from "react-aria-components";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import { IconButton } from "@/general/frontend/ui/controls/IconButton";
import { cx } from "@/general/frontend/ui/classes";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Checkbox, SearchField } from "./fields";
import "./fields.css";
import "./RadioCards.css";
import "./Finder.css";

/** One thing that can be found and chosen. */
export interface FinderItem {
  value: string;
  label: string;
  /** A line under the label: what kind of thing it is, where it is from. */
  description?: ReactNode;
  /** Content drawn before the label (a face). It is not part of the row's name and must hold nothing interactive. */
  leading?: ReactNode;
  /** A few words at the end of the row (a role). Words only: it sits inside the row's click target. */
  note?: ReactNode;
  /** More words the search matches besides the label: a segment, a publisher. */
  keywords?: string;
  /** What the row opens to under it when its Details button is pressed, to tell similar items apart. */
  details?: ReactNode;
  /**
   * An item that can no longer be found (a withdrawn listing). It is listed while chosen, so it can be removed, and
   * never among the matches.
   */
  unlisted?: boolean;
}

export interface FinderProps {
  /** The visible label of the whole finder; it also names the group for screen readers. */
  label: ReactNode;
  /** A line under the label. */
  description?: ReactNode;
  /** Whether one item is chosen (radios; choosing another replaces it) or several (checkboxes). */
  selection: "single" | "multiple";
  /** Everything that can be chosen, in the order to offer it. */
  items: FinderItem[];
  /** The chosen items' values, in the order chosen. */
  value: string[];
  onChange: (value: string[]) => void;
  /** Names the list of chosen items for screen readers: "Chosen members". */
  chosenLabel: string;
  /** What the chosen list says while nothing is chosen. */
  emptyChosen: string;
  /** The search box's visible label: "Add members". */
  searchLabel: string;
  searchPlaceholder?: string;
  /** The screen's own filter controls, drawn beside the search. They are given what the search matches, to count. */
  renderFilters?: (matched: FinderItem[]) => ReactNode;
  /** Whether an item passes the screen's own filters. */
  filter?: (item: FinderItem) => boolean;
  /** Resets the screen's own filters; Clear filters calls it after emptying the search. */
  onClearFilters?: () => void;
  /** The screen's control for one chosen item, at the end of its row in the chosen list (its weight). */
  renderChosenControl?: (item: FinderItem) => ReactNode;
  /** What the matches say when there are none. */
  noMatches?: ReactNode;
  /** Shown under the chosen list, and marks the finder invalid, while set ("Choose at least one persona."). */
  errorMessage?: string;
  /** How many matches are drawn at first, and how many more each Show more adds. */
  pageSize?: number;
  className?: string;
}

/** Whether every word typed is somewhere in the item's label or keywords, ignoring case. */
function matchesSearch(item: FinderItem, search: string): boolean {
  const hay = `${item.label} ${item.keywords ?? ""}`.toLowerCase();
  return search
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => hay.includes(word));
}

/** The chosen list, the search and filters, and a page of matches. */
export function Finder({
  label,
  description,
  selection,
  items,
  value,
  onChange,
  chosenLabel,
  emptyChosen,
  searchLabel,
  searchPlaceholder,
  renderFilters,
  filter,
  onClearFilters,
  renderChosenControl,
  noMatches = "Nothing matches.",
  errorMessage,
  pageSize = 8,
  className,
}: FinderProps) {
  const labelId = useId();
  const descId = useId();
  const errorId = useId();
  const detailsPrefix = useId();
  const [search, setSearch] = useState("");
  const [pages, setPages] = useState(1);
  const [open, setOpen] = useState<string | null>(null);

  const byValue = new Map(items.map((item) => [item.value, item]));
  // A value with no item (a choice from an older list) has nothing to show and is left out of the chosen list.
  const chosen = value.map((v) => byValue.get(v)).filter((item): item is FinderItem => Boolean(item));
  const matched = items.filter((item) => !item.unlisted && matchesSearch(item, search));
  const results = filter ? matched.filter(filter) : matched;
  const page = results.slice(0, pages * pageSize);
  const narrowed = search.trim() !== "" || results.length < matched.length;

  const find = (text: string) => {
    setSearch(text);
    // A new search starts at its first page: the rows shown before belong to another question.
    setPages(1);
  };
  const clear = () => {
    find("");
    onClearFilters?.();
  };
  const toggle = (item: string, selected: boolean) =>
    onChange(selected ? [...value.filter((v) => v !== item), item] : value.filter((v) => v !== item));
  const detailsId = (item: FinderItem) => `${detailsPrefix}-${item.value}`;

  /**
   * What follows a row's click target: its note and Details button, then, while open, the details under the row.
   * Outside the click target, so pressing Details chooses nothing.
   */
  const rest = (item: FinderItem) => (
    <>
      {(item.note || item.details) && (
        <span className="finder-row-end">
          {item.note && <span className="finder-note">{item.note}</span>}
          {item.details && (
            <IconButton
              glyph="chevron-down"
              label={`Details of ${item.label}`}
              aria-expanded={open === item.value}
              aria-controls={open === item.value ? detailsId(item) : undefined}
              onPress={() => setOpen(open === item.value ? null : item.value)}
            />
          )}
        </span>
      )}
      {item.details && open === item.value && (
        <div id={detailsId(item)} className="finder-details">
          {item.details}
        </div>
      )}
    </>
  );

  const rows =
    selection === "multiple" ? (
      <ul className="finder-rows">
        {page.map((item) => (
          <li key={item.value} className="finder-row">
            <Checkbox
              className="finder-pick"
              description={item.description}
              leading={item.leading}
              isSelected={value.includes(item.value)}
              onChange={(selected) => toggle(item.value, selected)}
            >
              {item.label}
            </Checkbox>
            {rest(item)}
          </li>
        ))}
      </ul>
    ) : (
      <RadioGroup
        className="finder-radios"
        aria-labelledby={labelId}
        value={value[0] ?? null}
        onChange={(item) => onChange([item])}
      >
        <ul className="finder-rows">
          {page.map((item) => (
            <li key={item.value} className="finder-row">
              <Radio item={item} />
              {rest(item)}
            </li>
          ))}
        </ul>
      </RadioGroup>
    );

  return (
    <div
      role="group"
      aria-labelledby={labelId}
      // A group cannot carry aria-invalid, so the error is part of its description and announced as an alert, and
      // data-invalid only drives the heavier frame (as on ChoiceList).
      aria-describedby={[description ? descId : "", errorMessage ? errorId : ""].join(" ").trim() || undefined}
      className={cx("field finder", className)}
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
      <ul className="finder-chosen" aria-label={chosenLabel}>
        {chosen.length === 0 && <li className="finder-empty">{emptyChosen}</li>}
        {chosen.map((item) => (
          <li key={item.value} className="finder-chosen-row">
            <span className="finder-chosen-item">
              {item.leading && <span className="check-leading">{item.leading}</span>}
              <span className="check-text">
                <span className="check-label">{item.label}</span>
                {item.description && <span className="check-desc">{item.description}</span>}
              </span>
            </span>
            <span className="finder-chosen-actions">
              {renderChosenControl?.(item)}
              <IconButton glyph="close" label={`Remove ${item.label}`} onPress={() => toggle(item.value, false)} />
            </span>
          </li>
        ))}
      </ul>
      {errorMessage && (
        <span id={errorId} className="field-error" role="alert">
          {errorMessage}
        </span>
      )}
      <div className="finder-tools">
        <SearchField
          className="finder-search"
          label={searchLabel}
          placeholder={searchPlaceholder}
          value={search}
          onChange={find}
        />
        {renderFilters?.(matched)}
      </div>
      {/* A live region, so a screen reader hears the matches change as the search is typed. */}
      <span role="status" className="field-desc">
        Showing {page.length} of {results.length}
      </span>
      {results.length === 0 ? (
        <div className="finder-rows finder-empty">
          <span>{noMatches}</span>
          {narrowed && (
            <Button variant="link" onPress={clear}>
              <UiGlyph name="close" />
              Clear filters
            </Button>
          )}
        </div>
      ) : (
        rows
      )}
      {page.length < results.length && (
        <div>
          <Button size="sm" onPress={() => setPages(pages + 1)}>
            Show more
          </Button>
        </div>
      )}
    </div>
  );
}

/** One match as a radio: the drawn dot, what leads the row, the label and its line, all one click target. */
function Radio({ item }: { item: FinderItem }) {
  const labelId = useId();
  const descId = useId();
  return (
    <RadioField
      className="finder-radio-field"
      value={item.value}
      // The label element wraps more than the name, so the name is pointed at the label and the line describes it.
      aria-labelledby={labelId}
      aria-describedby={item.description ? descId : undefined}
    >
      <RadioButton className="finder-pick finder-radio">
        <span className="radio-dot" aria-hidden="true" />
        {item.leading && <span className="check-leading">{item.leading}</span>}
        <span className="check-text">
          <span id={labelId} className="check-label">
            {item.label}
          </span>
          {item.description && (
            <span id={descId} className="check-desc">
              {item.description}
            </span>
          )}
        </span>
      </RadioButton>
    </RadioField>
  );
}
