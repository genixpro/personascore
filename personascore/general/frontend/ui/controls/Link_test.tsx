// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { useLocation } from "react-router";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Link, NavItem } from "./Link";

function Where() {
  const location = useLocation();
  return <output aria-label="Location">{location.pathname + location.search}</output>;
}

describe("Link and NavItem", () => {
  it("navigates in the app without reloading, and marks the current page", async () => {
    const { user } = renderWithProviders(
      <>
        <nav aria-label="Sections">
          <NavItem href="/projects/d1/personas">Personas</NavItem>
          <NavItem href="/projects/d1/evidence">Evidence</NavItem>
        </nav>
        <Link href="?persona=F-2">Second persona</Link>
        <Where />
      </>,
      { path: "/projects/d1/personas" },
    );
    expect(screen.getByRole("link", { name: "Personas" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "Evidence" }).getAttribute("aria-current")).toBeNull();
    await user.click(screen.getByRole("link", { name: "Evidence" }));
    expect(screen.getByLabelText("Location").textContent).toBe("/projects/d1/evidence");
    expect(screen.getByRole("link", { name: "Evidence" }).getAttribute("aria-current")).toBe("page");
    await user.click(screen.getByRole("link", { name: "Second persona" }));
    expect(screen.getByLabelText("Location").textContent).toBe("/projects/d1/evidence?persona=F-2");
  });
});
