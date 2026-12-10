// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** PageOutline: jump links to a long page's sections, in page order, marking the one in view. */
import { act, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { PageOutline } from "./PageOutline";

const ITEMS = [
  { id: "pains", label: "Pains", count: 3 },
  { id: "triggers", label: "Triggers", count: 0 },
  { id: "notes", label: "Notes" },
];

/** The outline with the sections it points at, as a screen renders them. */
function Page() {
  return (
    <>
      <PageOutline label="Research" items={ITEMS} />
      {ITEMS.map((item) => (
        <section key={item.id} id={item.id}>
          {item.label} content
        </section>
      ))}
    </>
  );
}

describe("PageOutline", () => {
  it("lists a link per section, in page order, each pointing at its section with its count", () => {
    renderWithProviders(<Page />);
    const nav = screen.getByRole("navigation", { name: "Research outline" });
    const links = Array.from(nav.querySelectorAll("a"));
    expect(
      links.map((a) => [a.getAttribute("href"), a.textContent]),
      "expected one link per section in order, with its count when it has one",
    ).toEqual([
      ["#pains", "Pains3"],
      ["#triggers", "Triggers0"],
      ["#notes", "Notes"],
    ]);
  });

  it("marks the first section current until another is chosen, then moves focus into the chosen one", async () => {
    const { user } = renderWithProviders(<Page />);
    const current = () =>
      screen
        .getAllByRole("link")
        .filter((a) => a.getAttribute("aria-current") === "location")
        .map((a) => a.getAttribute("href"));
    expect(current(), "the first section is current before the reader moves").toEqual(["#pains"]);
    await user.click(screen.getByRole("link", { name: /Triggers/ }));
    expect(current(), "the chosen section becomes the current one").toEqual(["#triggers"]);
    expect(document.activeElement?.id, "focus lands in the chosen section, for keyboard users").toBe("triggers");
  });

  it("marks the first section in page order of those scrolled into view, and keeps it while none is", () => {
    // jsdom has no IntersectionObserver: a stand-in records the callback so the test can report what is in view.
    let report: (entries: { target: Element; isIntersecting: boolean }[]) => void = () => {};
    const observed: string[] = [];
    class FakeObserver {
      constructor(callback: typeof report) {
        report = callback;
      }
      observe(element: Element) {
        observed.push(element.id);
      }
      disconnect() {}
    }
    vi.stubGlobal("IntersectionObserver", FakeObserver);
    try {
      renderWithProviders(<Page />);
      expect(observed, "every section on the page is watched").toEqual(["pains", "triggers", "notes"]);
      const current = () =>
        screen
          .getAllByRole("link")
          .filter((a) => a.getAttribute("aria-current") === "location")
          .map((a) => a.getAttribute("href"));
      const el = (id: string) => document.querySelector(`#${id}`)!;
      act(() =>
        report([
          { target: el("notes"), isIntersecting: true },
          { target: el("triggers"), isIntersecting: true },
        ]),
      );
      expect(current(), "of two sections in view, the earlier on the page is current").toEqual(["#triggers"]);
      act(() =>
        report([
          { target: el("notes"), isIntersecting: false },
          { target: el("triggers"), isIntersecting: false },
        ]),
      );
      expect(current(), "with nothing in view, the last section seen stays current").toEqual(["#triggers"]);
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
