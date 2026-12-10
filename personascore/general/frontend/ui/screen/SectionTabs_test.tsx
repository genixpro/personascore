// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** SectionTabs: a screen's sections on one page, in the order given, drawn as SectionNav is. */
import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { SectionNav } from "./SectionNav";
import { SectionTabs } from "./SectionTabs";

const SECTIONS = [
  { id: "own", label: "Your site" },
  { id: "competitors", label: "Competitors" },
];

describe("SectionNav", () => {
  it("marks one section current when another's address begins with it", () => {
    const sections = [
      { href: "/improve", label: "Loops", end: true },
      { href: "/improve/optimize", label: "Optimize content" },
    ];
    renderWithProviders(<SectionNav screen="Improve" sections={sections} />, { path: "/improve/optimize/opt_1" });
    const current = screen.getAllByRole("link").filter((l) => l.getAttribute("aria-current") === "page");
    expect(
      current.map((l) => l.textContent),
      "only the section the page is under",
    ).toEqual(["Optimize content"]);
  });
});

describe("SectionTabs", () => {
  it("lists the sections in the order given, shows the selected one's content and reports a choice", async () => {
    const onChange = vi.fn<(section: string) => void>();
    const { user } = renderWithProviders(
      <SectionTabs screen="Scores" sections={SECTIONS} selected="own" onChange={onChange}>
        Score content
      </SectionTabs>,
    );
    const names = screen.getAllByRole("tab").map((t) => t.textContent);
    expect(names, `expected the sections in the order given, got ${names.join(", ")}`).toEqual([
      "Your site",
      "Competitors",
    ]);
    expect(screen.getByRole("tablist", { name: "Scores sections" }), "the row is named after its screen").toBeTruthy();
    expect(screen.getByRole("tabpanel").textContent, "the selected section's panel holds the content").toBe(
      "Score content",
    );
    await user.click(screen.getByRole("tab", { name: "Competitors" }));
    expect(onChange, "expected choosing a tab to report its section id").toHaveBeenCalledWith("competitors");
  });

  it("draws the same row and tabs as SectionNav, so sections look alike on every screen", () => {
    renderWithProviders(
      <>
        <SectionTabs screen="Scores" sections={SECTIONS} selected="own" onChange={() => {}}>
          Content
        </SectionTabs>
        <SectionNav
          screen="Persona"
          sections={[
            { href: "/role", label: "Role" },
            { href: "/pains", label: "Pain points" },
          ]}
        />
      </>,
      { path: "/role" },
    );
    const tabsRow = screen.getByRole("tablist").className;
    const navRow = screen.getByRole("navigation", { name: "Persona sections" }).className;
    expect(tabsRow, "expected SectionTabs' row to carry the shared section-tabs class").toContain("section-tabs");
    expect(navRow, "expected SectionNav's row to carry the shared section-tabs class").toContain("section-tabs");
    const tab = screen.getByRole("tab", { name: "Your site" }).className;
    const link = screen.getByRole("link", { name: "Role" });
    expect(tab, "expected each SectionTabs tab to carry the shared section-tab class").toContain("section-tab");
    expect(link.className, "expected each SectionNav link to carry the shared section-tab class").toContain(
      "section-tab",
    );
    expect(link.getAttribute("aria-current"), "the section whose page is showing is marked current").toBe("page");
  });
});
