// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Radio cards: one choice from a few, each a card with a label and a line, chosen by click or arrow keys. */
import { screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { RadioCards, type RadioCardOption } from "./RadioCards";

const ROLES: RadioCardOption[] = [
  { value: "decider", label: "Decision maker", description: "Signs off the purchase" },
  { value: "champion", label: "Champion", description: "Pushes for it inside the team" },
  { value: "user", label: "User", description: "Uses it every day" },
];

/** The cards over local state, with the value printed, as a form uses them. */
function Pick({ initial = null, errorMessage }: { initial?: string | null; errorMessage?: string }) {
  const [value, setValue] = useState<string | null>(initial);
  return (
    <>
      <RadioCards
        label="Their part in buying"
        description="Pick the one that fits best."
        options={ROLES}
        value={value}
        onChange={setValue}
        isRequired
        errorMessage={errorMessage}
      />
      <output>{value ?? ""}</output>
    </>
  );
}

const shown = () => screen.getByRole("status").textContent;

describe("RadioCards", () => {
  it("is a labelled, required radio group whose options are named by their label and described by their line", () => {
    renderWithProviders(<Pick />);
    const group = screen.getByRole("radiogroup", { name: "Their part in buying" });
    expect(group.getAttribute("aria-required"), "the group says a choice is needed").toBe("true");
    expect(
      screen.getByRole("radio", { name: "Decision maker", description: /Signs off the purchase/ }),
      "an option is named by its label alone and described by its line",
    ).toBeTruthy();
  });

  it("reports the clicked card's value", async () => {
    const { user } = renderWithProviders(<Pick />);
    await user.click(screen.getByText("Champion"));
    expect(shown(), "clicking a card chooses it").toBe("champion");
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "Champion" }).checked, "and it shows chosen").toBe(true);
  });

  it("moves the choice with the arrow keys", async () => {
    const { user } = renderWithProviders(<Pick initial="decider" />);
    await user.tab();
    expect(document.activeElement, "Tab lands on the chosen card").toBe(
      screen.getByRole("radio", { name: "Decision maker" }),
    );
    await user.keyboard("{ArrowDown}");
    expect(shown(), "an arrow chooses the next card").toBe("champion");
    await user.keyboard("{ArrowUp}");
    expect(shown(), "and back").toBe("decider");
  });

  it("shows its error, announced and marking the group invalid, while one is given", () => {
    renderWithProviders(<Pick errorMessage="Choose their part in buying." />);
    const group = screen.getByRole("radiogroup", { description: /Choose their part in buying\./ });
    expect(group.dataset.invalid, "the group is marked invalid and described by its error").toBe("true");
  });

  it("shows no error line without an error", () => {
    renderWithProviders(<Pick />);
    expect(screen.getByRole("radiogroup").dataset.invalid, "a valid group is not marked").toBeUndefined();
  });
});
