/**
 * Step strip: where a person is in a flow of a few steps (the new-persona wizard), shown above the step's content.
 *
 * A flow whose steps all start with an answer (a Judge's editor) is `anyOrder`: its upcoming steps are links as well.
 *
 * It is a navigation landmark named by the caller holding an ordered list of the steps. The current step is marked
 * `aria-current="step"`; a done step is a kit Link back to its page, so earlier answers can be revisited; an upcoming
 * step is plain text, neither a link nor focusable, because the flow decides when it opens. A "Step N of M" line
 * describes the landmark, so a screen reader announces the position on reaching it. The list wraps on a phone.
 */
import { useId } from "react";
import { cx } from "@/general/frontend/ui/classes";
import { Link } from "@/general/frontend/ui/controls/Link";
import "./StepStrip.css";

/** One step of the flow. */
export interface Step {
  id: string;
  label: string;
  /** Where the step's page is; a done step with one becomes a link back to it. */
  href?: string;
}

export interface StepStripProps {
  /** The flow's name; it names the landmark ("New persona"). */
  label: string;
  /** Every step, in order. */
  steps: readonly Step[];
  /** The id of the step showing now. */
  current: string;
  /** The ids of the steps already done. The current step is never shown as a link, even when done. */
  done: readonly string[];
  /** The steps can be taken in any order, so one that is not done yet links to its page too. */
  anyOrder?: boolean;
  className?: string;
}

/** The steps in a row, numbered, with the current one marked and the done ones linked. */
export function StepStrip({ label, steps, current, done, anyOrder, className }: StepStripProps) {
  const countId = useId();
  const finished = new Set(done);
  const index = steps.findIndex((s) => s.id === current);
  return (
    <nav aria-label={label} aria-describedby={countId} className={cx("step-strip", className)}>
      <p id={countId} className="step-strip-count">
        Step {index + 1} of {steps.length}
      </p>
      <ol className="step-strip-list">
        {steps.map((step, i) => {
          const state = step.id === current ? "current" : finished.has(step.id) ? "done" : "upcoming";
          const body = (
            <>
              <span className="step-number" aria-hidden="true">
                {state === "done" ? "✓" : i + 1}
              </span>
              <span className="step-label">{step.label}</span>
              {/* The tick is hidden, so "done" is said in words for screen readers. */}
              {state === "done" && <span className="visually-hidden"> (done)</span>}
            </>
          );
          return (
            <li key={step.id} className="step" data-state={state}>
              {state === "current" ? (
                <span className="step-body" aria-current="step">
                  {body}
                </span>
              ) : (state === "done" || anyOrder) && step.href ? (
                <Link href={step.href} className="step-body step-link">
                  {body}
                </Link>
              ) : (
                <span className="step-body">{body}</span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
