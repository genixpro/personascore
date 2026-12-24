// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** The step strip: an ordered, named list of a flow's steps that marks the current one and links back to done ones. */
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { StepStrip, type Step } from "./StepStrip";

const STEPS: Step[] = [
  { id: "start", label: "Start", href: "/new/start" },
  { id: "who", label: "Who they are", href: "/new/who" },
  { id: "buying", label: "Their part in buying", href: "/new/buying" },
  { id: "research", label: "What to research", href: "/new/research" },
  { id: "review", label: "Review", href: "/new/review" },
];

function strip(current = "buying", done = ["start", "who"]) {
  return renderWithProviders(<StepStrip label="New persona" steps={STEPS} current={current} done={done} />);
}

describe("StepStrip", () => {
  it("is a named navigation landmark holding an ordered list of every step", () => {
    strip();
    const nav = screen.getByRole("navigation", { name: "New persona" });
    const list = within(nav).getByRole("list");
    expect(list.tagName, "the steps are an ordered list").toBe("OL");
    expect(within(list).getAllByRole("listitem"), "one item per step").toHaveLength(5);
  });

  it("marks only the current step with aria-current=step and says which of how many it is", () => {
    strip();
    const marked = document.querySelectorAll('[aria-current="step"]');
    expect(marked, "exactly one step is current").toHaveLength(1);
    expect(marked[0]?.textContent, "and it is the current one").toContain("Their part in buying");
    expect(screen.getByText("Step 3 of 5"), "the strip says where the person is").toBeTruthy();
    expect(
      screen.getByRole("navigation").getAttribute("aria-describedby"),
      "and that count describes the navigation",
    ).toBe(screen.getByText("Step 3 of 5").id);
  });

  it("links done steps back to their pages", () => {
    strip();
    const links = within(screen.getByRole("navigation")).getAllByRole("link");
    expect(
      links.map((l) => l.getAttribute("href")),
      "only the done steps are links",
    ).toEqual(["/new/start", "/new/who"]);
    expect(links[0]?.textContent, "a done step is announced as done").toMatch(/done/i);
  });

  it("leaves upcoming steps inert: not links, not focusable", async () => {
    const { user } = strip();
    const upcoming = screen.getByText("Review").closest("li");
    expect(upcoming?.querySelector("a, [tabindex]"), "an upcoming step has nothing to activate").toBeNull();
    const focused = () => (document.activeElement?.tagName === "A" ? (document.activeElement.textContent ?? "") : "");
    await user.tab();
    expect(focused(), "Tab reaches the first done step").toContain("Start");
    await user.tab();
    expect(focused(), "then the second").toContain("Who they are");
    await user.tab();
    expect(focused(), "and then leaves the strip: no current or upcoming step takes focus").toBe("");
  });

  it("does not link the current step even when it is also done", () => {
    strip("who", ["start", "who", "buying"]);
    const links = within(screen.getByRole("navigation")).getAllByRole("link");
    expect(
      links.map((l) => l.textContent),
      "the current step is not a link to itself",
    ).not.toContain(expect.stringContaining("Who they are"));
    expect(links, "a done step after the current one still links").toHaveLength(2);
  });

  it("links every step but the current one when the flow can be taken in any order", () => {
    renderWithProviders(<StepStrip label="Judge" steps={STEPS} current="buying" done={["start"]} anyOrder />);
    const links = within(screen.getByRole("navigation")).getAllByRole("link");
    expect(links.map((l) => l.getAttribute("href"))).toEqual([
      "/new/start",
      "/new/who",
      "/new/research",
      "/new/review",
    ]);
    expect(links[2]?.textContent, "an open step is not announced as done").not.toMatch(/done/i);
  });
});
