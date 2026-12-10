// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * useStepFocus: after a change of step, focus that fell outside the step's content goes to its first control; focus
 * a step put on its own field stays; the first render moves nothing.
 */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { useStepFocus } from "./useStepFocus";

/** A two-step flow: a Next button outside the content, and each step's own controls inside it. */
function Flow({ step, ownFocus = false }: { step: string; ownFocus?: boolean }) {
  const area = useStepFocus(step);
  return (
    <>
      <div ref={area}>
        {step === "one" ? (
          <input key="one" aria-label="First field" />
        ) : (
          // oxlint-disable-next-line jsx-a11y/no-autofocus -- the case under test: a step that focuses its own field
          <input key="two" aria-label="Second field" autoFocus={ownFocus} />
        )}
        <input aria-label="Later field" />
      </div>
      <button type="button">Next</button>
    </>
  );
}

afterEach(cleanup);

describe("useStepFocus", () => {
  it("leaves focus alone when the flow first opens", () => {
    render(<Flow step="one" />);
    expect(document.activeElement).toBe(document.body);
  });

  it("moves focus left outside the content to the new step's first control", () => {
    const { rerender } = render(<Flow step="one" />);
    screen.getByRole("button", { name: "Next" }).focus();
    rerender(<Flow step="two" />);
    expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Second field" }));
  });

  it("keeps focus a step put inside its own content", () => {
    const { rerender } = render(<Flow step="one" />);
    screen.getByRole("textbox", { name: "Later field" }).focus();
    rerender(<Flow step="two" ownFocus />);
    expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Second field" }));
  });
});
