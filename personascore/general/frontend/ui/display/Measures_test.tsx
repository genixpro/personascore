// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Measures: the score dial and the confidence diamond, their levels, and the marks that frame them. */
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import {
  CONFIDENCE_LEVELS,
  ConfidenceGlyph,
  ConfidenceMark,
  SCORE_LEVEL_FLOORS,
  ScoreGlyph,
  ScoreMark,
  scoreLevel,
} from "./Measures";

/** The one glyph an element holds. */
function glyph(container: HTMLElement): SVGElement {
  const found = container.querySelectorAll<SVGElement>("svg.measure-glyph");
  expect(found.length).toBe(1);
  return found[0] as SVGElement;
}

describe("scoreLevel", () => {
  it("has a few levels below 50 and one every five points from 50", () => {
    expect(SCORE_LEVEL_FLOORS.filter((floor) => floor < 50)).toEqual([0, 20, 35]);
    expect(SCORE_LEVEL_FLOORS.filter((floor) => floor >= 50)).toEqual([50, 55, 60, 65, 70, 75, 80, 85, 90, 95]);
  });

  it("puts a score on the level whose floor it has reached", () => {
    const cases: [number, number][] = [
      [0, 0],
      [19, 0],
      [20, 1],
      [34, 1],
      [35, 2],
      [49, 2],
      [50, 3],
      [54, 3],
      [55, 4],
      [69, 6],
      [70, 7],
      [94, 11],
      [95, 12],
      [100, 12],
    ];
    for (const [score, level] of cases) expect([score, scoreLevel(score)]).toEqual([score, level]);
  });

  it("follows the figure as printed, and keeps a stray value on the scale", () => {
    expect(scoreLevel(49.6)).toBe(scoreLevel(50)); // printed as "50", so drawn as 50
    expect(scoreLevel(-5)).toBe(0);
    expect(scoreLevel(140)).toBe(12);
  });
});

describe("ScoreGlyph", () => {
  it("draws a different picture for every level in one box", () => {
    const pictures = SCORE_LEVEL_FLOORS.map((floor) => {
      const { container, unmount } = renderWithProviders(<ScoreGlyph score={floor} />);
      const svg = glyph(container);
      const drawn = { box: svg.getAttribute("viewBox"), level: svg.dataset.level, picture: svg.innerHTML };
      unmount();
      return drawn;
    });
    expect(new Set(pictures.map((p) => p.box))).toEqual(new Set(["0 0 16 16"]));
    expect(pictures.map((p) => p.level)).toEqual(SCORE_LEVEL_FLOORS.map((_, level) => String(level)));
    expect(new Set(pictures.map((p) => p.picture)).size).toBe(SCORE_LEVEL_FLOORS.length);
  });

  it("is a picture only: hidden from assistive technology, at a size from the kit's set", () => {
    const { container } = renderWithProviders(<ScoreGlyph score={72} size="lg" />);
    const svg = glyph(container);
    expect(svg.getAttribute("aria-hidden")).toBe("true");
    expect(svg.dataset.measure).toBe("score");
    expect(svg.dataset.size).toBe("lg");
  });
});

describe("ConfidenceGlyph", () => {
  it("draws a different picture for every level in the same box as the score glyph", () => {
    const pictures = CONFIDENCE_LEVELS.map((level) => {
      const { container, unmount } = renderWithProviders(<ConfidenceGlyph level={level} />);
      const svg = glyph(container);
      const drawn = { box: svg.getAttribute("viewBox"), level: svg.dataset.level, picture: svg.innerHTML };
      unmount();
      return drawn;
    });
    expect(new Set(pictures.map((p) => p.box))).toEqual(new Set(["0 0 16 16"]));
    expect(pictures.map((p) => p.level)).toEqual(["1", "2", "3", "4", "5"]);
    expect(new Set(pictures.map((p) => p.picture)).size).toBe(5);
  });
});

describe("ScoreMark", () => {
  it("says the score beside its glyph, as a whole number", () => {
    const { container } = renderWithProviders(<ScoreMark score={71.6} />);
    expect(container.textContent).toBe("Score 72");
    expect(glyph(container).dataset.level).toBe(String(scoreLevel(72)));
    expect(container.querySelector(".fig")?.textContent).toBe("72");
  });

  it("still says the score when only the glyph is drawn", () => {
    const { container } = renderWithProviders(<ScoreMark score={72} figure={false} />);
    expect(container.textContent).toBe("Score 72");
    expect(container.querySelector(".fig")).toBeNull();
  });

  it("carries the confidence in the same mark when given one", () => {
    const { container } = renderWithProviders(<ScoreMark score={72} confidence={4} />);
    expect(container.textContent).toBe("Score 72, high confidence");
    expect(container.querySelectorAll("svg.measure-glyph").length).toBe(2);
  });

  it("is unframed at the default size unless asked otherwise", () => {
    const { container, rerender } = renderWithProviders(<ScoreMark score={72} />);
    const mark = () => container.querySelector<HTMLElement>(".measure");
    expect(mark()?.dataset.framed).toBeUndefined();
    expect(mark()?.dataset.size).toBe("md");
    rerender(<ScoreMark score={72} framed size="sm" />);
    expect(mark()?.dataset.framed).toBe("");
    expect(mark()?.dataset.size).toBe("sm");
    expect(glyph(container).dataset.size).toBe("sm");
  });
});

describe("ConfidenceMark", () => {
  it("names the level in words, and says what the word rates", () => {
    const words = CONFIDENCE_LEVELS.map((level) => {
      const { container, unmount } = renderWithProviders(<ConfidenceMark level={level} />);
      const text = container.textContent;
      unmount();
      return text;
    });
    expect(words).toEqual([
      "Very low confidence",
      "Low confidence",
      "Moderate confidence",
      "High confidence",
      "Very high confidence",
    ]);
  });

  it("still says the level when only the glyph is drawn", () => {
    const { container } = renderWithProviders(<ConfidenceMark level={2} word={false} framed />);
    expect(container.textContent).toBe("Low confidence");
    expect(container.querySelector(".measure-word")).toBeNull();
    expect(container.querySelector<HTMLElement>(".measure")?.dataset.framed).toBe("");
  });
});
