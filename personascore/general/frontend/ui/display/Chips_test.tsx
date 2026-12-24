// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The chips: no mark relies on colour alone, change tags explain themselves to screen readers, and figures are set
 * in the figures face.
 */
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { ChangeTag, OutOfDateTag, PersonaChip, SeverityChip, StatusMark, Value } from "./Chips";

describe("chips", () => {
  it("never rely on colour: severity and status carry words, and statuses a glyph", () => {
    renderWithProviders(
      <>
        <SeverityChip severity="high" />
        <StatusMark tone="holds">Well evidenced</StatusMark>
        <StatusMark tone="not-hold">Contradicted</StatusMark>
      </>,
    );
    expect(screen.getByText("High").textContent, "the severity is announced with what it rates").toBe("Severity: High");
    const holds = screen.getByText("Well evidenced").closest(".status")!;
    expect(holds.querySelector("svg.glyph-check"), "a status that holds is drawn with a check").not.toBeNull();
    expect(
      screen.getByText("Contradicted").closest(".status")!.querySelector("svg.glyph-cross"),
      "a status that does not hold is drawn with a cross",
    ).not.toBeNull();
  });

  it("explain change tags to screen readers, and show nothing when unchanged", () => {
    const { container } = renderWithProviders(
      <>
        <ChangeTag change="new" />
        <ChangeTag change="unchanged" />
        <OutOfDateTag stale={false} />
        <OutOfDateTag stale what="scorecard" />
      </>,
    );
    expect(container.querySelectorAll(".tag"), "only the new and the stale items are tagged").toHaveLength(2);
    expect(screen.getByText(/^New/).textContent, "the tag says since when").toBe("New since the previous update");
    expect(screen.getByText(/^Out of date/).textContent, "the tag names what is stale and why").toContain(
      "this scorecard rests on has changed and has not been re-checked",
    );
  });

  it("set figures in the figures face and words in the text face", () => {
    renderWithProviders(
      <>
        <Value>$212,000</Value>
        <Value>Present</Value>
      </>,
    );
    expect(screen.getByText("$212,000").className, "a value with a digit is a figure").toBe("fig");
    expect(screen.getByText("Present").className, "a value of words stays in the text face").toBe("value-text");
  });

  it("show a persona's head crop, and the whole portrait only when it has none", () => {
    const portrait = "data:image/webp;base64,V0hPTEU=";
    const { container } = renderWithProviders(
      <>
        <PersonaChip name="CFO" character={{ first_name: "Ada", portrait, face: "data:image/webp;base64,RkFDRQ==" }} />
        <PersonaChip name="Buyer" character={{ first_name: "Lee", portrait }} />
      </>,
    );
    const [waistUp, headOnly] = [...container.querySelectorAll("img")].map((img) => img.getAttribute("src"));
    expect(waistUp, "a waist-up portrait is too much figure for a chip").toBe("data:image/webp;base64,RkFDRQ==");
    expect(headOnly, "an older portrait already frames the head").toBe(portrait);
  });
});
