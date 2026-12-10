// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Choice list: a labelled checklist, each row with a line, where a locked row stays chosen and says why. */
import { screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { ChoiceList, type ChoiceRow } from "./ChoiceList";

const ROWS: ChoiceRow[] = [
  { value: "role", label: "Their role", description: "What they do and answer for", locked: "Every persona needs it." },
  { value: "goals", label: "Goals", description: "What they want to get done" },
  { value: "objections", label: "Objections", description: "What would stop them buying" },
];

/** The list over local state, with the value printed, as a form uses it. */
function Pick({ initial, errorMessage }: { initial: string[]; errorMessage?: string }) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <ChoiceList label="What to research" rows={ROWS} value={value} onChange={setValue} errorMessage={errorMessage} />
      <output>{value.join(",")}</output>
    </>
  );
}

const shown = () => screen.getByRole("status").textContent;

describe("ChoiceList", () => {
  it("is one labelled group of checkboxes, each named by its label and described by its line", () => {
    renderWithProviders(<Pick initial={["goals"]} />);
    expect(screen.getByRole("group", { name: "What to research" }), "the rows are one named group").toBeTruthy();
    const goals = screen.getByRole<HTMLInputElement>("checkbox", {
      name: "Goals",
      description: "What they want to get done",
    });
    expect(goals.checked, "a chosen row is checked, named by its label and described by its line").toBe(true);
  });

  it("toggles a row on click and with Space, reporting the rows' order", async () => {
    const { user } = renderWithProviders(<Pick initial={[]} />);
    await user.tab();
    expect(document.activeElement, "Tab skips the locked row").toBe(screen.getByRole("checkbox", { name: "Goals" }));
    await user.keyboard(" ");
    expect(shown(), "Space toggles the focused row, and a locked row is always part of the value").toBe("role,goals");
    await user.click(screen.getByText("Objections"));
    expect(shown(), "clicking adds a row, in the rows' order").toBe("role,goals,objections");
  });

  it("keeps a locked row checked and disabled, with its reason", async () => {
    const { user } = renderWithProviders(<Pick initial={["goals"]} />);
    const role = screen.getByRole<HTMLInputElement>("checkbox", {
      name: "Their role",
      description: /Every persona needs it\./,
    });
    expect(role.checked, "a locked row is checked even when the value leaves it out, and says why").toBe(true);
    expect(role.disabled, "and cannot be changed").toBe(true);
    await user.click(screen.getByText("Their role"));
    expect(shown(), "clicking it changes nothing").toBe("goals");
  });

  it("shows its error, announced and marking the group invalid, while one is given", () => {
    renderWithProviders(<Pick initial={[]} errorMessage="Choose at least one more section." />);
    const group = screen.getByRole("group", {
      name: "What to research",
      description: "Choose at least one more section.",
    });
    expect(group.dataset.invalid, "the group is marked invalid and described by its error").toBe("true");
    expect(screen.getByRole("alert").textContent, "the error is announced").toBe("Choose at least one more section.");
  });

  it("draws a row's leading content inside its click target without adding it to the name", async () => {
    const onChange = vi.fn<(value: string[]) => void>();
    const rows: ChoiceRow[] = [
      { value: "p1", label: "Ops lead", description: "Runs the floor", leading: <span data-testid="chip">OL</span> },
      { value: "p2", label: "Founder", leading: <span>FO</span> },
    ];
    const { user } = renderWithProviders(<ChoiceList label="Personas" rows={rows} value={[]} onChange={onChange} />);
    expect(
      screen.getByRole("checkbox", { name: "Ops lead", description: "Runs the floor" }),
      "the leading content is not part of the name or the description",
    ).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: "Founder" }), "nor of the name of a row without a line").toBeTruthy();
    await user.click(screen.getByTestId("chip"));
    expect(onChange, "clicking the leading content toggles the row").toHaveBeenCalledWith(["p1"]);
  });
});
