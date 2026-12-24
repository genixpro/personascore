// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The compact preview on the sharing and moderation screens, and the whole research it lays out on one page: the
 * role summary, each chosen section's findings (each marked first-hand or not, with a chip per source), its guesses
 * kept apart behind a disclosure, the list of sources and the searches behind a disclosure. Rendered directly with
 * sample research (personas_testing.ts); no API is involved.
 */
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { DirectoryDetail, ResearchReportOut } from "@/general/frontend/backend_api/types";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { claim, research, source } from "../personas_testing";
import { ProfilePreview, ResearchRecord } from "./ProfilePreview";

const renderFindings = (found: ResearchReportOut = research()) =>
  renderWithProviders(<ResearchRecord research={found} />);

/** A shared persona as the sharing and moderation screens load it. */
function listing(overrides: Partial<DirectoryDetail> = {}): DirectoryDetail {
  return {
    id: "listing_one",
    snapshot_version: "v1",
    publisher: "Acme",
    origin: "community",
    character: null,
    name: "Purchasing agent",
    segment: "Procurement",
    buying_role: "gatekeeper",
    description: "Compares suppliers before anything is bought.",
    researched_at: "2026-12-08T00:00:00Z",
    research: research(),
    ...overrides,
  };
}

/** The statement of each finding listed in the section headed `title`; its guesses are not findings. */
function claimsIn(title: RegExp): (string | null)[] {
  const list = screen.queryByRole("list", { name: new RegExp(`${title.source.replace("^", "")}.* found`) });
  // Each finding's chips are a list of their own, so only the statement (the finding's first paragraph) is read.
  return list
    ? within(list)
        .getAllByRole("listitem")
        .filter((li) => li.parentElement === list)
        .map((li) => li.querySelector("p")?.textContent ?? null)
    : [];
}

describe("ProfilePreview", () => {
  it("heads the preview with who the persona is and who published it", () => {
    renderWithProviders(<ProfilePreview profile={listing()} />);
    expect(screen.getByText("Purchasing agent"), "the name").toBeTruthy();
    expect(screen.getByText("Procurement · Gatekeeper"), "where they work and their part").toBeTruthy();
    expect(screen.getByText("Compares suppliers before anything is bought."), "the description").toBeTruthy();
    expect(screen.getByText("PA").closest("[data-avatar]"), "initials in place of a portrait").toBeTruthy();
    expect(screen.getByRole("region", { name: "Their role" }), "then the research").toBeTruthy();
  });

  it("heads the preview with the head crop of a waist-up portrait", () => {
    const character = {
      first_name: "Rosa",
      portrait: "data:image/webp;base64,V0hPTEU=",
      face: "data:image/webp;base64,RkFDRQ==",
    };
    renderWithProviders(<ProfilePreview profile={listing({ character })} />);
    expect(screen.getByRole("img", { name: /^Portrait of Rosa/ }).getAttribute("src")).toBe(character.face);
  });

  it("says when there is no research yet", () => {
    renderWithProviders(<ProfilePreview profile={listing({ research: null })} />);
    expect(screen.getByText("No research yet.")).toBeTruthy();
  });

  it("gives its sections no ids, so several previews can share a screen", () => {
    const { container } = renderWithProviders(
      <>
        <ProfilePreview profile={listing()} />
        <ProfilePreview profile={listing({ id: "listing_two" })} />
      </>,
    );
    expect(container.querySelector('[id^="research-"]'), "no section anchors").toBeNull();
  });
});

describe("ResearchRecord", () => {
  it("shows the role summary with a chip for each source it rests on", () => {
    renderFindings();
    const role = screen.getByRole("region", { name: "Their role" });
    expect(role.textContent, "the summary as written").toContain(
      "Owns the roadmap and reports product health to the founders.",
    );
    expect(
      within(within(role).getByRole("list", { name: "Sources" }))
        .getAllByRole("listitem")
        .map((li) => li.textContent),
      "its two sources, each by its number in the list of sources and its site",
    ).toEqual(["1reddit.com, source 1, opens in a new tab", "2pricing.example, source 2, opens in a new tab"]);
  });

  it("keeps the assessment beside its particular finding and preserves the source", () => {
    const reason = "Two practitioner interviews describe the same pain.";
    const { container } = renderFindings(research({ claims: [claim({ confidence: { level: 4, reason } })] }));
    const finding = screen.getByText(reason).closest("li");
    expect(finding?.querySelector<SVGElement>('[data-measure="confidence"]')?.dataset.level).toBe("4");
    expect(finding?.textContent).toContain("First-hand");
    expect(container.querySelectorAll('[data-measure="confidence"]')).toHaveLength(1);
  });

  it("says so when no source was found for the role summary", () => {
    renderFindings(research({ role_source_ids: [] }));
    const role = screen.getByRole("region", { name: "Their role" });
    expect(within(role).queryByRole("list"), "no chips").toBeNull();
    expect(role.textContent, "and the absence is stated, not left blank").toContain(
      "No source was found for this summary.",
    );
  });

  it("lists the claims that have a source under Pains, Triggers and Objections, by their kind", () => {
    renderFindings();
    expect(claimsIn(/^Pains/), "the pain with a source").toEqual([
      "Dashboards get built and then nobody acts on them.",
    ]);
    expect(claimsIn(/^Triggers/), "the trigger").toEqual([
      "A board meeting is coming and the founders want adoption numbers.",
    ]);
    expect(claimsIn(/^Objections/), "the objection").toEqual(["Pricing that starts cheap and climbs with usage."]);
    expect(
      screen.getByRole("heading", { level: 3, name: "Pains 1" }),
      "each heading counts only the claims with a source",
    ).toBeTruthy();
  });

  it("keeps claims without a source out of the findings, behind a disclosure that says they are guesses", async () => {
    const { user } = renderFindings();
    const guess = "Engineers resent every hour spent on tracking code.";
    expect(claimsIn(/^Pains/), "a claim with no source is never a finding, though it is a pain by kind").not.toContain(
      guess,
    );
    const toggle = within(screen.getByRole("region", { name: /^Pains/ })).getByRole("button", {
      name: "Unsupported guesses (1)",
    });
    expect(toggle.getAttribute("aria-expanded"), "closed at first").toBe("false");
    await user.click(toggle);
    const pains = screen.getByRole("region", { name: /^Pains/ });
    expect(pains.textContent, "why these are set apart").toContain(
      "No source was found for these, so they are guesses to check before you rely on them.",
    );
    expect(pains.textContent, "the guess, under its own section").toContain(guess);
    expect(
      within(screen.getByRole("region", { name: /^Triggers/ })).queryByRole("button", { name: /Unsupported/ }),
      "a section with no guesses offers none",
    ).toBeNull();
  });

  it("treats a backing this build does not know as unsupported, never as a finding", () => {
    renderFindings(
      research({
        claims: [claim({ statement: "A claim from a newer server.", backing: "rumoured" as "none" })],
      }),
    );
    expect(claimsIn(/^Pains/), "not among the findings").toEqual([]);
    expect(screen.getByRole("button", { name: "Unsupported guesses (1)" }), "but among the guesses").toBeTruthy();
  });

  it("shows only the sections the research was asked for, including the new kinds", () => {
    renderFindings(
      research({
        researched_modules: ["role", "pains", "tools"],
        claims: [claim(), claim({ id: "claim_t", kind: "tool", statement: "They live in spreadsheets." })],
      }),
    );
    expect(
      screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent),
      "the role, the chosen sections in order and the sources; no Triggers or Objections that were never asked for",
    ).toEqual(["Their role", "Pains 1", "Tools & workflow 1", "Sources 3"]);
    expect(claimsIn(/^Tools/), "the new kind's claim under its own heading").toEqual(["They live in spreadsheets."]);
  });

  it("offers no guesses when every claim has a source", () => {
    renderFindings(research({ claims: [claim()] }));
    expect(screen.queryByRole("button", { name: /Unsupported/ }), "nothing to set apart").toBeNull();
  });

  it("says nothing with a source was found for a kind that has no backed claim", () => {
    renderFindings(research({ claims: [claim()] }));
    expect(
      screen.getByRole("region", { name: /^Triggers/ }).textContent,
      "the section stays, saying it is empty",
    ).toContain("Nothing with a source was found.");
  });

  it("marks a first-hand claim and a cited one with different words", () => {
    renderFindings();
    const marks = (title: RegExp) =>
      [...screen.getByRole("region", { name: title }).querySelectorAll(".status")].map((mark) => mark.textContent);
    expect(marks(/^Pains/), "people in the role speaking for themselves").toEqual(["First-hand"]);
    expect(marks(/^Objections/), "pages written about them").toEqual(["Other sources"]);
    expect(
      screen.getByText(/people in this role speaking for themselves/).textContent,
      "and the two words are explained once, above the findings",
    ).toContain("Other sources pages written about them.");
  });

  it("links a source's chip to its page in a new tab, without telling that page where the visitor came from", () => {
    renderFindings();
    const pains = screen.getByRole("region", { name: /^Pains/ });
    const chip = within(pains).getByRole("link", { name: "reddit.com, source 1, opens in a new tab" });
    expect(chip.getAttribute("href"), "the source's own address").toBe(
      "https://www.reddit.com/r/ProductManagement/comments/1/dashboards",
    );
    expect(chip.getAttribute("target"), "opened in a new tab").toBe("_blank");
    expect(chip.getAttribute("rel"), "with no referrer and no way back into this tab").toBe("noreferrer noopener");
    expect(chip.closest("li")?.getAttribute("title"), "hovering names the page").toBe(
      "What does your dashboard look like?",
    );
  });

  it("draws a source that has no address as a chip that is not a link", () => {
    renderFindings();
    const triggers = screen.getByRole("region", { name: /^Triggers/ });
    expect(
      within(triggers)
        .getAllByRole("link")
        .map((a) => a.textContent),
      "only the source with an address is a link",
    ).toEqual(["1reddit.com, source 1, opens in a new tab"]);
    const unlinked = within(triggers).getByText("g2.com");
    expect(unlinked.closest("a"), "the site alone is not a link").toBeNull();
    expect(unlinked.textContent, "and still carries its number").toBe("3g2.com, source 3");
  });

  it("leaves out a source id the research does not hold, rather than drawing an empty chip", () => {
    renderFindings(research({ claims: [claim({ source_ids: ["src_1", "src_missing"] })] }));
    expect(
      within(screen.getByRole("region", { name: /^Pains/ })).getAllByRole("link"),
      "one chip, for the source that exists",
    ).toHaveLength(1);
  });

  it("lists every source with its site, its title when it has one and a link to the page", () => {
    renderFindings();
    const sources = screen.getByRole("region", { name: /^Sources/ });
    const rows = within(sources).getAllByRole("listitem");
    expect(rows, "one row per source, in the research's order").toHaveLength(3);
    expect(rows[0].textContent, "site, that it is first-hand, title and address").toBe(
      "1reddit.comFirst-handWhat does your dashboard look like?www.reddit.com/r/ProductManagement/comments/1/dashboards (opens in a new tab)",
    );
    expect(rows[1].textContent, "a source with no title shows its site and address only").toBe(
      "2pricing.examplepricing.example/analytics (opens in a new tab)",
    );
    expect(within(rows[1]).getByRole("link").getAttribute("rel"), "the link is as careful as a chip's").toBe(
      "noreferrer noopener",
    );
    expect(within(rows[2]).queryByRole("link"), "a source with no address has no link").toBeNull();
    expect(rows[2].textContent, "and says why").toContain("Only the site is known, not the page.");
  });

  it("names a source by its address's host when the API sent no site", () => {
    renderFindings(
      research({ sources: [source({ domain: "", url: "https://www.capterra.com/p/1/reviews" })], claims: [claim()] }),
    );
    expect(
      within(screen.getByRole("region", { name: /^Pains/ })).getByRole("link").textContent,
      "the chip is not left without a name",
    ).toContain("capterra.com");
  });

  it("keeps the searches that were run behind a disclosure, closed until asked for", async () => {
    const { user } = renderFindings();
    const toggle = screen.getByRole("button", { name: "Web searches run (2)" });
    expect(toggle.getAttribute("aria-expanded"), "closed at first").toBe("false");
    await user.click(toggle);
    expect(toggle.getAttribute("aria-expanded"), "opened by its button").toBe("true");
    expect(screen.getByText("head of product dashboards nobody uses"), "the first search").toBeTruthy();
    expect(screen.getByText("product analytics pricing overage"), "and the second").toBeTruthy();
  });

  it("offers no searches disclosure when none were recorded", () => {
    renderFindings(research({ searches: [] }));
    expect(screen.queryByRole("button", { name: /Web searches run/ }), "nothing to disclose").toBeNull();
  });
});
