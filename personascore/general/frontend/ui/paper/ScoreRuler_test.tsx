// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** The ruler is a picture beside figures: hidden from assistive technology, and drawn where the figures say. */
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { ScoreRuler } from "./ScoreRuler";

describe("ScoreRuler", () => {
  it("is hidden from assistive technology, since the figures are always written beside it", () => {
    const { container } = renderWithProviders(<ScoreRuler score={74} low={68} high={79} line={60} />);
    expect(container.querySelector(".p-ruler")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("draws the band from the lowest to the highest grading, the mark at the score and the line at the threshold", () => {
    const { container } = renderWithProviders(<ScoreRuler score={74} low={68} high={79} line={60} />);
    const ruler = container.querySelector<HTMLElement>(".p-ruler")!;
    expect(ruler.style.getPropertyValue("--p-score"), "the mark").toBe("74%");
    expect(ruler.style.getPropertyValue("--p-low"), "the band's start").toBe("68%");
    expect(ruler.style.getPropertyValue("--p-high"), "the band's end").toBe("79%");
    expect(ruler.style.getPropertyValue("--p-line"), "the threshold").toBe("60%");
    expect(ruler.querySelector(".p-ruler-band"), "a band is drawn").not.toBeNull();
  });

  it("keeps every position on the scale and draws no band without a range", () => {
    const { container } = renderWithProviders(<ScoreRuler score={104} low={null} high={null} />);
    const ruler = container.querySelector<HTMLElement>(".p-ruler")!;
    expect(ruler.style.getPropertyValue("--p-score"), "a stray score stops at the end").toBe("100%");
    expect(ruler.querySelector(".p-ruler-band"), "no range: no band").toBeNull();
    expect(ruler.querySelector(".p-ruler-line"), "no threshold: no line").toBeNull();
  });

  it("draws an earlier score faintly under the current one, for a before-and-after reading", () => {
    const { container } = renderWithProviders(
      <ScoreRuler score={79} low={74} high={83} previous={{ score: 52, low: 46, high: 57 }} line={60} />,
    );
    const ruler = container.querySelector<HTMLElement>(".p-ruler")!;
    expect(ruler.style.getPropertyValue("--p-was"), "the earlier mark").toBe("52%");
    expect(ruler.style.getPropertyValue("--p-was-low"), "its band's start").toBe("46%");
    expect(ruler.style.getPropertyValue("--p-was-high"), "its band's end").toBe("57%");
    expect(ruler.querySelector(".p-ruler-was-band"), "its band is drawn").not.toBeNull();
    expect(ruler.querySelector(".p-ruler-was-mark"), "and its mark").not.toBeNull();
    expect(ruler.dataset.compare, "the ruler makes room for two readings").toBe("");
  });

  it("draws no earlier reading when none is given", () => {
    const { container } = renderWithProviders(<ScoreRuler score={79} />);
    expect(container.querySelector(".p-ruler-was-mark")).toBeNull();
  });
});
