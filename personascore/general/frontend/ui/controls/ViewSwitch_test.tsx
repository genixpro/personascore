// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** The Grid · List switch: grid by default, the choice remembered per key, and still usable when storage fails. */
import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Button } from "./Button";
import { useStoredChoice, useStoredView, ViewSwitch } from "./ViewSwitch";

const KEY = "personascore-test-view";

/** A screen that shows its stored view and lets the person switch it. */
function Screen() {
  const [view, setView] = useStoredView(KEY);
  return (
    <>
      <ViewSwitch view={view} onChange={setView} />
      <p>showing {view}</p>
    </>
  );
}

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("ViewSwitch", () => {
  it("starts in the grid when nothing is remembered", () => {
    renderWithProviders(<Screen />);
    expect(screen.getByRole("radiogroup", { name: "View" })).toBeTruthy();
    expect(screen.getByRole("radio", { name: "Grid" }).getAttribute("aria-checked")).toBe("true");
    expect(screen.getByText("showing grid")).toBeTruthy();
  });

  it("remembers List across an unmount and a fresh mount", async () => {
    const first = renderWithProviders(<Screen />);
    await first.user.click(screen.getByRole("radio", { name: "List" }));
    expect(screen.getByText("showing list")).toBeTruthy();
    first.unmount();

    renderWithProviders(<Screen />);
    expect(screen.getByRole("radio", { name: "List" }).getAttribute("aria-checked")).toBe("true");
    expect(screen.getByText("showing list")).toBeTruthy();
  });

  it("falls back to the grid and still switches when storage throws", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    const { user } = renderWithProviders(<Screen />);
    expect(screen.getByText("showing grid")).toBeTruthy();
    await user.click(screen.getByRole("radio", { name: "List" }));
    expect(screen.getByText("showing list")).toBeTruthy();
  });
});

const LENSES = ["scores", "panel", "pages"] as const;

/** A screen with three named views of the same things, remembered under one key. */
function Lenses() {
  const [lens, setLens] = useStoredChoice(KEY, LENSES, "scores");
  return (
    <>
      <Button onPress={() => setLens("pages")}>Pages</Button>
      <p>showing {lens}</p>
    </>
  );
}

describe("useStoredChoice", () => {
  it("starts at the fallback and remembers a choice across a fresh mount", async () => {
    const first = renderWithProviders(<Lenses />);
    expect(screen.getByText("showing scores")).toBeTruthy();
    await first.user.click(screen.getByRole("button", { name: "Pages" }));
    first.unmount();
    renderWithProviders(<Lenses />);
    expect(screen.getByText("showing pages")).toBeTruthy();
  });

  it("ignores a stored value that is not one of the choices", () => {
    localStorage.setItem(KEY, "list");
    renderWithProviders(<Lenses />);
    expect(screen.getByText("showing scores"), "another switch's value is not a lens").toBeTruthy();
  });
});
