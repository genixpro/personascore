// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Nested choices: a row turns all its parts on or off and opens to show them; parts toggle one by one. */
import { screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { NestedChoices, type NestedRow } from "./NestedChoices";

const ROWS: NestedRow[] = [
  {
    value: "website",
    title: "Website scoring",
    parts: [
      { value: "home", title: "Home page" },
      { value: "pricing", title: "Pricing page" },
      { value: "signup", title: "Sign-up journey", available: false, tag: "Coming soon" },
    ],
  },
  { value: "copy", title: "Copy critique", parts: [{ value: "headlines", title: "Headlines" }] },
];

/** The rows over local state, with the value printed in rows' order, as a form uses them. */
function Pick({ initial }: { initial: string[] }) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <NestedChoices
        label="Scope"
        rows={ROWS}
        value={value}
        onChange={setValue}
        errorMessage={value.length ? undefined : "Choose at least one part."}
      />
      <output>{value.join(",")}</output>
    </>
  );
}

const shown = () => screen.getByRole("status").textContent;

describe("NestedChoices", () => {
  it("shows a row's parts only while the row is on", () => {
    renderWithProviders(<Pick initial={["headlines"]} />);
    expect(screen.queryByRole("checkbox", { name: /Home page/ }), "an off row keeps its parts closed").toBeNull();
    expect(screen.getByRole("checkbox", { name: /Headlines/ }), "an on row shows its parts").toBeTruthy();
  });

  it("turns on every part that can be chosen when its row is ticked, and opens it", async () => {
    const { user } = renderWithProviders(<Pick initial={[]} />);
    await user.click(screen.getByText("Website scoring"));
    expect(shown(), "both available parts are chosen; the coming-soon one is not").toBe("home,pricing");
    const soon = screen.getByRole<HTMLInputElement>("checkbox", { name: /Sign-up journey/ });
    expect(soon.disabled, "a coming-soon part is listed but cannot be chosen").toBe(true);
    expect(screen.getByText("Coming soon"), "and it says why").toBeTruthy();
  });

  it("marks a partly-on row with a dash and a count, and turns all of it off when ticked fully on then off", async () => {
    const { user } = renderWithProviders(<Pick initial={["home"]} />);
    const row = screen.getByRole<HTMLInputElement>("checkbox", { name: /Website scoring/ });
    expect(row.indeterminate, "one of two parts on shows the row as partly on").toBe(true);
    expect(screen.getByText("1 of 2"), "the count says how much of the row is on").toBeTruthy();
    await user.click(screen.getByText("Website scoring"));
    expect(shown(), "a partly-on row ticked turns fully on").toBe("home,pricing");
    await user.click(screen.getByText("Website scoring"));
    expect(shown(), "ticked again, it turns off").toBe("");
  });

  it("toggles one part on its own, and closes the row when its last part goes", async () => {
    const { user } = renderWithProviders(<Pick initial={["home", "pricing", "headlines"]} />);
    await user.click(screen.getByText("Pricing page"));
    expect(shown(), "unticking one part leaves the others").toBe("home,headlines");
    await user.click(screen.getByText("Headlines"));
    expect(shown(), "the last part of a row can be unticked").toBe("home");
    expect(screen.queryByRole("checkbox", { name: /Headlines/ }), "and the row closes").toBeNull();
  });

  it("is one labelled group, invalid with its error while nothing is chosen", () => {
    renderWithProviders(<Pick initial={[]} />);
    const group = screen.getByRole("group", { name: "Scope" });
    expect(group.dataset.invalid, "the group is marked invalid").toBe("true");
    expect(screen.getByRole("alert").textContent, "the error is announced").toBe("Choose at least one part.");
  });
});
