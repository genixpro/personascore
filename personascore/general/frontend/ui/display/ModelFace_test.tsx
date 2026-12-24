// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** A grading model's character, its thinking meter and its score blocks: decoration, with the facts always in words. */
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EffortMeter, ModelFace, modelName, ScoreBlocks, WeightBar } from "./ModelFace";

const face = (container: HTMLElement) => container.querySelector<SVGElement>(".model-face");
const eye = (container: HTMLElement) => Number(container.querySelector("ellipse")?.getAttribute("ry"));

describe("ModelFace", () => {
  it.each([
    ["gpt-6-luna", "openai"],
    ["claude-haiku-5-5", "claude"],
    ["gemini-3.1-flash-lite", "gemini"],
    ["anthropic:claude-haiku-5-5", "claude"],
    ["openai:operator-model", "other"],
  ])("draws %s with the %s mark, hidden from assistive technology", (model, maker) => {
    const { container } = render(<ModelFace model={model} effort="medium" />);
    expect(face(container)?.dataset.maker).toBe(maker);
    expect(face(container)?.getAttribute("aria-hidden"), "its name always stands beside it").toBe("true");
  });

  it("opens its eyes wider the harder the model thinks", () => {
    const sizes = ["low", "medium", "high", "xhigh", "max"].map((effort) =>
      eye(render(<ModelFace model="gpt-6-luna" effort={effort} />).container),
    );
    expect(sizes).toEqual([...sizes].sort((a, b) => a - b));
    expect(new Set(sizes).size, "each level looks different").toBe(5);
  });

  it("marks a model it does not recognise with its initial", () => {
    const { container } = render(<ModelFace model="openai:operator-model" effort="medium" />);
    expect(container.querySelector("text")?.textContent).toBe("O");
  });
});

describe("modelName", () => {
  it("names the models we know and leaves the rest as the operator wrote them", () => {
    expect(modelName("gpt-6-luna")).toBe("GPT-6 Luna");
    expect(modelName("claude-haiku-5-5")).toBe("Claude Haiku 5.5");
    expect(modelName("gemini-3.1-flash-lite")).toBe("Gemini 3.1 Flash Lite");
    expect(modelName("openai:operator-model")).toBe("operator-model");
  });
});

describe("EffortMeter", () => {
  it("fills a bar per level and says the level in words", () => {
    const { container, rerender } = render(<EffortMeter effort="medium" />);
    expect(container.textContent).toBe("Medium");
    expect(container.querySelectorAll("[data-on]")).toHaveLength(2);
    expect(container.querySelectorAll(".effort-bar"), "three levels are usual").toHaveLength(3);
    rerender(<EffortMeter effort="max" />);
    expect(container.querySelectorAll("[data-on]"), "a higher level adds bars").toHaveLength(5);
  });
});

describe("ScoreBlocks", () => {
  it("draws one block per score and gives the count as text", () => {
    const { container, rerender } = render(<ScoreBlocks model="gpt-6-luna" count={3} />);
    expect(container.querySelectorAll(".score-block")).toHaveLength(3);
    expect(container.textContent).toBe("3 scores");
    rerender(<ScoreBlocks model="gpt-6-luna" count={1} />);
    expect(container.textContent).toBe("1 score");
  });
});

describe("WeightBar", () => {
  it("splits the bar by weight, in each maker's colour", () => {
    const parts = [
      { key: "a", model: "gpt-6-luna", weight: 3 },
      { key: "b", model: "claude-haiku-5-5", weight: 1 },
    ];
    const { container } = render(<WeightBar parts={parts} />);
    const drawn = [...container.querySelectorAll<HTMLElement>("[data-maker]")];
    expect(drawn.map((part) => [part.dataset.maker, part.style.flexGrow])).toEqual([
      ["openai", "3"],
      ["claude", "1"],
    ]);
  });
});
