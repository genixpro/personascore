// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * ScreenHeader: the page's one h1, a browser tab title that reads from the most specific part outwards, a breadcrumb
 * trail back to the screens above, and actions laid out by the header in one fixed order on every screen.
 */
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Button } from "@/general/frontend/ui/controls/Button";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { ScreenHeader } from "./ScreenHeader";

describe("ScreenHeader", () => {
  it("heads a list page with its name and explanation, and names it in the tab", () => {
    renderWithProviders(<ScreenHeader title="Projects" explain="One per product." context="Acme" />);
    expect(screen.getByRole("heading", { level: 1 }).textContent, "the screen's name is the page heading").toBe(
      "Projects",
    );
    expect(screen.getByText("One per product."), "the explanation sits under the heading").toBeTruthy();
    expect(document.title, "the tab reads screen, context, product").toBe("Projects · Acme · Persona Score");
  });

  it("heads an item's page with the item's name, under the kind of thing it is", () => {
    renderWithProviders(<ScreenHeader label="Project" title="Acme launch" />);
    expect(screen.getByRole("heading", { level: 1 }).textContent, "the item's own name is the page heading").toBe(
      "Acme launch",
    );
    expect(screen.getByText("Project"), "the kind of thing is the line above").toBeTruthy();
    expect(document.title, "the tab reads item, kind, product, with no empty segment").toBe(
      "Acme launch · Project · Persona Score",
    );
  });

  it("leads back to the screens above through a breadcrumb trail, outermost first", () => {
    renderWithProviders(
      <ScreenHeader
        title="Score run"
        trail={[
          { label: "Scoring", href: "/p/1/scoring" },
          { label: "Homepage", href: "/p/1/scoring/homepage" },
        ]}
      />,
    );
    const trail = screen.getByRole("navigation", { name: "Breadcrumb" });
    const links = within(trail).getAllByRole("link");
    expect(
      links.map((link) => [link.textContent, link.getAttribute("href")]),
      "each screen above is a link, outermost first",
    ).toEqual([
      ["Scoring", "/p/1/scoring"],
      ["Homepage", "/p/1/scoring/homepage"],
    ]);
    expect(within(trail).queryByText("Score run"), "the current screen is the title, not a crumb").toBeNull();
  });

  it("has no breadcrumb on a screen at the top of its section", () => {
    renderWithProviders(<ScreenHeader title="Personas" />);
    expect(screen.queryByRole("navigation"), "nothing above it to lead back to").toBeNull();
  });

  it("lays out the view switch, then the secondary actions, then the primary action last", () => {
    renderWithProviders(
      <ScreenHeader
        title="Personas"
        // Passed in an order unlike the layout, so the test shows the header decides the order.
        primary={<Button variant="pri">Add persona</Button>}
        secondary={
          <>
            <Button>New committee</Button>
            <Button>Import</Button>
          </>
        }
        view={<Button>Grid</Button>}
      />,
    );
    expect(
      screen.getAllByRole("button").map((button) => button.textContent),
      "view first, the primary at the far end",
    ).toEqual(["Grid", "New committee", "Import", "Add persona"]);
  });

  it("draws no action row when the screen has no actions", () => {
    const { container } = renderWithProviders(<ScreenHeader title="Team" />);
    expect(container.querySelector(".screen-actions"), "no empty row beside the title").toBeNull();
  });
});
