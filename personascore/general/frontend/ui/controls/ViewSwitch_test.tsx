// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** The Grid · List switch: grid by default, the choice remembered per key, and still usable when storage fails. */
import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { useStoredView, ViewSwitch } from "./ViewSwitch";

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
