/**
 * The kit's **Grid · List** switch for a screen that lists things (personas, scorecards): a grid of cards by
 * default, or compact rows for scanning many at once. The browser remembers the choice under a key the screen
 * names, so a founder who prefers rows is not sent back to the grid on every visit, and each screen keeps its own.
 */
import { useCallback, useState } from "react";
import type { Key } from "react-aria-components";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import { Segmented, ToggleButton } from "./ToggleButton";
import "./ViewSwitch.css";

/** The two layouts of a collection: cards in a grid, or one row per item. */
export type CollectionView = "grid" | "list";

/** The choice remembered under `key`, when it is one of `choices`; otherwise (nothing stored, an unknown value) the fallback. */
function stored<T extends string>(key: string, choices: readonly T[], fallback: T): T {
  // localStorage can throw (blocked storage, some private modes), not just return null.
  try {
    const value = localStorage.getItem(key);
    return choices.find((choice) => choice === value) ?? fallback;
  } catch {
    return fallback;
  }
}

/**
 * One of a few named choices and a setter that also remembers it under `key`, for a switch between views of the
 * same things that is not Grid and List (the project overview's Scores, Panel and Pages). The key and the
 * choices are read once, on the first render.
 */
export function useStoredChoice<T extends string>(
  key: string,
  choices: readonly T[],
  fallback: T,
): [T, (choice: T) => void] {
  // An initialiser function, so storage is read only on the first render.
  const [choice, setChoice] = useState<T>(() => stored(key, choices, fallback));
  const choose = useCallback(
    (next: T) => {
      setChoice(next);
      try {
        localStorage.setItem(key, next);
      } catch {
        // Storage can be unavailable; the choice then lasts for this visit only.
      }
    },
    [key],
  );
  return [choice, choose];
}

const VIEWS = ["grid", "list"] as const;

/**
 * The chosen view and a setter that also remembers it under `key` (one key per screen, such as
 * "personascore-scorecards-view"). Anything but a stored "list" is the grid.
 */
export function useStoredView(key: string): [CollectionView, (view: CollectionView) => void] {
  return useStoredChoice(key, VIEWS, "grid");
}

export interface ViewSwitchProps {
  /** The layout shown now. */
  view: CollectionView;
  /** Called with the layout the person chose. */
  onChange: (view: CollectionView) => void;
  className?: string;
}

/** **Grid · List**, usually among a screen header's actions. Arrow keys move between the two. */
export function ViewSwitch({ view, onChange, className }: ViewSwitchProps) {
  return (
    <Segmented
      aria-label="View"
      className={className ? `view-switch ${className}` : "view-switch"}
      value={view}
      // The group never allows an empty choice, so the key is always one of the two ids below.
      onChange={(key: Key | null) => onChange(key === "list" ? "list" : "grid")}
    >
      <ToggleButton id="grid">
        <UiGlyph name="grid" />
        Grid
      </ToggleButton>
      <ToggleButton id="list">
        <UiGlyph name="list" />
        List
      </ToggleButton>
    </Segmented>
  );
}
