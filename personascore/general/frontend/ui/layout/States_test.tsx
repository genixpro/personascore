// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Empty, ErrorState, Loading } from "./States";

describe("states", () => {
  it("announce loading politely and errors at once, with the server's words and a retry", async () => {
    const onRetry = vi.fn<() => void>();
    const { user } = renderWithProviders(
      <>
        <Loading label="Loading personas" />
        <ErrorState
          title="Personas could not be loaded"
          error={new Error("The server did not answer.")}
          onRetry={onRetry}
        />
      </>,
    );
    expect(screen.getByRole("status").textContent).toContain("Loading personas…");
    const alert = screen.getByRole("alert");
    expect(alert.textContent).toContain("Personas could not be loaded");
    expect(alert.textContent).toContain("The server did not answer.");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("show a lasting failure quietly, with the screen's own detail instead of an error message", () => {
    // A failure from earlier work is part of the page, not news: role=status, so it is not announced on every
    // visit, and the screen's list replaces the (absent) error message.
    renderWithProviders(
      <ErrorState compact announce={false} title="2 items could not be processed">
        <ul>
          <li>Lease.pdf: unreadable</li>
        </ul>
      </ErrorState>,
    );
    expect(screen.queryByRole("alert"), "a quiet error state must not be an alert").toBeNull();
    const status = screen.getByRole("status");
    expect(status.textContent, "the title and the screen's own detail").toContain("2 items could not be processed");
    expect(status.textContent, "the screen's own detail").toContain("Lease.pdf: unreadable");
  });

  it("offer a way out of a failure that a retry will not mend, beside the server's words", () => {
    renderWithProviders(
      <ErrorState
        title="This persona could not be opened"
        error={new Error("Not found")}
        action={<a href="/x">All personas</a>}
      />,
    );
    const alert = screen.getByRole("alert");
    expect(alert.textContent, "the reason is still shown").toContain("Not found");
    expect(screen.getByRole("link", { name: "All personas" }), "the way out sits in the state").toBeTruthy();
  });

  it("say what is empty and offer the next action", () => {
    renderWithProviders(
      <Empty title="No projects yet" action={<button type="button">New project</button>}>
        Create a project.
      </Empty>,
    );
    expect(screen.getByText("No projects yet")).toBeTruthy();
    expect(screen.getByRole("button", { name: "New project" })).toBeTruthy();
  });

  it("show a page's loading state with placeholder lines hidden from assistive technology", () => {
    renderWithProviders(<Loading label="Loading personas" />);
    const status = screen.getByRole("status");
    expect(status.querySelectorAll(".state-skeleton-line").length, "lines that stand in for the page").toBe(3);
    expect(status.querySelector(".state-skeleton")?.getAttribute("aria-hidden"), "decoration only").toBe("true");
    expect(status.textContent, "only the label is read out").toBe("Loading personas…");
  });

  it.each(["grid", "list", "detail"] as const)("reserves a decorative %s layout with one status", (layout) => {
    renderWithProviders(<Loading layout={layout} label="Loading personas" />);
    const status = screen.getByRole("status");
    expect(status.querySelector<HTMLElement>("[data-skeleton-layout]")?.dataset.skeletonLayout).toBe(layout);
    expect(status.querySelector("[data-skeleton-layout]")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("show a compact loading state, for a panel, without placeholder lines", () => {
    renderWithProviders(<Loading compact label="Loading committees" />);
    const status = screen.getByRole("status");
    expect(status.classList.contains("state-compact")).toBe(true);
    expect(status.querySelector(".state-skeleton"), "a panel's wait is one line").toBeNull();
  });
});
