/**
 * Keeping a keyboard user's place in a step-by-step flow (the persona and scorecard wizards).
 *
 * A wizard's Back and Next sit outside the step's own content, and Next is often disabled on the step it opens, so
 * the browser drops focus to the top of the page when the step changes: a keyboard user would tab through the
 * skip link and the sidebar again on every step.
 */
import { useEffect, useRef } from "react";

/** What can take keyboard focus, in the order the browser would reach it. */
const FOCUSABLE =
  'input:not([disabled]), textarea:not([disabled]), select:not([disabled]), button:not([disabled], [tabindex="-1"]), a[href]';

/**
 * A ref for the element holding the current step's own content (not Back and Next). After `step` changes, unless
 * focus is already inside that content (a step that focuses its own first field keeps it), focus goes to the
 * content's first control, or the first in its `data-active` part when a step decides only part of what it shows.
 * The flow's first render is left alone, so the page opens like any other.
 */
export function useStepFocus(step: string) {
  const area = useRef<HTMLDivElement>(null);
  // The step last shown, so the first render (the page opening) is told apart from a change of step.
  const shown = useRef(step);
  useEffect(() => {
    if (shown.current === step) return;
    shown.current = step;
    const content = area.current;
    // Focus already in the step, such as its own first field, is where the user should be.
    if (!content || content.contains(document.activeElement)) return;
    const parts = [...content.querySelectorAll("[data-active]"), content];
    const first = parts.map((part) => part.querySelector<HTMLElement>(FOCUSABLE)).find((control) => control !== null);
    first?.focus();
  }, [step]);
  return area;
}
