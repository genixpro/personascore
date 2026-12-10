// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The persona profile (docs/design/persona-page.md) as a component: a header that names the persona once, and
 * Overview, Research and Sources tabs built from the sections the research was asked for. Rendered directly with
 * sample research (personas_testing.ts); no API is involved.
 */
import { screen, within } from "@testing-library/react";
import { useLocation } from "react-router";
import { describe, expect, it } from "vitest";
import type { ResearchReportOut } from "@/general/frontend/backend_api/types";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { claim, persona, research } from "../personas_testing";
import { PersonaProfile } from "./PersonaProfile";

/** The address's query, shown so a test can read which tab the address holds. */
function Address() {
  return <output aria-label="address">{useLocation().search}</output>;
}

/** The profile of the sample persona with `found` as its research, at `path`. */
function renderProfile(found: ResearchReportOut | null = research(), path = "/") {
  return renderWithProviders(
    <>
      <PersonaProfile subject={{ ...persona(), research: found }} label="Persona" empty={<p>Not researched yet</p>} />
      <Address />
    </>,
    { path },
  );
}

/** The headings of the Overview's section cards, in order. */
function cardTitles(): string[] {
  return screen.getAllByRole("article").map((card) => within(card).getByRole("heading").textContent ?? "");
}

describe("PersonaProfile", () => {
  it("names the persona once, in the page heading", () => {
    renderProfile();
    expect(screen.getByRole("heading", { level: 1 }).textContent, "the first name and role as the heading").toBe(
      "Jim the Head of Product",
    );
    expect(
      screen.getAllByText(/Head of Product/),
      "the name is not repeated in a chip, a card or the role section",
    ).toHaveLength(1);
  });

  it("gives the Overview a card for each section the research was asked for, in the registry's order", () => {
    renderProfile(
      research({
        researched_modules: ["role", "tools", "pains"],
        claims: [claim(), claim({ id: "c_tool", kind: "tool", statement: "They live in spreadsheets." })],
      }),
    );
    expect(cardTitles(), "pains before tools, and no card for a section never asked for").toEqual([
      "Pains 1",
      "Tools & workflow 1",
    ]);
  });

  it("shows a section's first-hand findings first on its card, at most two, and never a guess", () => {
    renderProfile(
      research({
        researched_modules: ["role", "pains"],
        claims: [
          claim({ id: "a", statement: "cited one", backing: "cited" }),
          claim({ id: "b", statement: "a guess", backing: "none", source_ids: [] }),
          claim({ id: "c", statement: "first-hand one" }),
          claim({ id: "d", statement: "cited two", backing: "cited" }),
        ],
      }),
      "/?project=p1",
    );
    const card = screen.getByRole("article");
    expect(
      // The findings' own list; each finding's chips are a list of their own, named "Sources".
      [...card.querySelectorAll("ul:not([aria-label]) > li > div > p")].map((p) => p.textContent),
      "the first-hand finding leads; the guess is never shown",
    ).toEqual(["first-hand one", "cited one"]);
    // The link to the rest keeps the rest of the address, such as the directory's destination project.
    expect(
      within(card)
        .getByRole("link", { name: /See all 3 pains/ })
        .getAttribute("href"),
      "and it links to the section on the Research tab",
    ).toBe("/?project=p1&tab=research#research-pains");
  });

  it("says in one line when a chosen section found nothing", () => {
    renderProfile(research({ researched_modules: ["role", "pains", "objections"], claims: [claim()] }));
    const card = screen.getAllByRole("article")[1];
    expect(card.textContent, "the empty section's card is its heading and one line").toBe(
      "Objections 0Nothing with a source was found.",
    );
  });

  it("shows a psychographics card's published figures when it has no findings, and links to the rest", () => {
    renderProfile(
      research({
        researched_modules: ["role", "psychographics"],
        claims: [],
        psychographics: [
          {
            source_ids: ["src_1"],
            data: {
              dimension: "work_value",
              trait: "Independence",
              kind: "rating",
              value: 5.2,
              scale: { low: 1, high: 7 },
              population: "Product managers",
              geography: "United States",
              year: 2025,
              coverage: "target",
            },
          },
        ],
      }),
    );
    const card = within(screen.getAllByRole("article")[0]);
    expect(card.getByRole("heading").textContent).toBe("Psychographics 1");
    expect(card.getByText("Independence · 5.2 on a scale of 1 to 7")).toBeTruthy();
    expect(card.getByRole("link", { name: "See psychographics" })).toBeTruthy();
  });

  it("opens the tab the address names and keeps a chosen tab in the address", async () => {
    const { user } = renderProfile(research(), "/?project=p1&tab=research");
    expect(screen.getByRole("tab", { name: "Research", selected: true }), "the address's tab is open").toBeTruthy();
    expect(
      screen.getByRole("navigation", { name: "Research outline" }).textContent,
      "the outline lists the chosen sections with their counts",
    ).toBe("Pains1Triggers1Objections1");
    await user.click(screen.getByRole("tab", { name: "Sources" }));
    expect(screen.getByLabelText("address").textContent, "the tab goes in the address; other parts stay").toBe(
      "?project=p1&tab=sources",
    );
    expect(screen.getByRole("heading", { name: /^Sources/ }), "and its content shows").toBeTruthy();
  });

  it("shows only the persona and the empty state, with no tabs, before any research", () => {
    renderProfile(null);
    expect(screen.queryByRole("tablist"), "nothing to divide into tabs").toBeNull();
    expect(screen.getByText("Not researched yet"), "the screen's explanation instead").toBeTruthy();
  });
});

describe("PersonaProfile when the role summary repeats the description", () => {
  it("says it once, as the role summary", () => {
    const summary = "Compares suppliers and negotiates the terms of an organization's purchases.";
    renderWithProviders(
      <PersonaProfile
        subject={{ ...persona({ description: summary }), research: research({ role_summary: summary }) }}
        label="Shared persona"
        empty={null}
      />,
    );
    expect(screen.getAllByText(summary), "not again under the name").toHaveLength(1);
  });
});

describe("PersonaProfile's portrait", () => {
  it("shows the generated portrait large, ahead of the name, as a profile photo", () => {
    renderProfile();
    const portrait = screen.getByRole("img", { name: "Portrait of Jim the Head of Product" });
    expect(portrait.getAttribute("src"), "the generated artwork").toBe("data:image/webp;base64,V0VCUA==");
    const heading = screen.getByRole("heading", { level: 1 });
    expect(
      portrait.compareDocumentPosition(heading) & Node.DOCUMENT_POSITION_FOLLOWING,
      "the portrait comes first, at the top left",
    ).toBeTruthy();
    expect(heading.querySelector("img"), "and is not repeated inside the heading").toBeNull();
  });

  it("holds the portrait's place with the role's initials until one is drawn", () => {
    renderWithProviders(
      <PersonaProfile
        subject={{ ...persona({ character: null, name: "Purchasing agent" }), research: research() }}
        label="Shared persona"
        empty={null}
      />,
    );
    expect(screen.queryByRole("img"), "no picture to show yet").toBeNull();
    expect(screen.getByText("PA").closest("[data-avatar]"), "the initials stand in for it").toBeTruthy();
    expect(screen.getByRole("heading", { level: 1 }).textContent, "the heading is the role alone").toBe(
      "Purchasing agent",
    );
  });
});
