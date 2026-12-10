// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** BrandMark: the official winking dial, drawn inline so it follows the app's theme rather than the system's. */
import { render } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { BrandMark } from "./BrandMark";

describe("BrandMark", () => {
  it("draws the winking dial at the logo's proportions, hidden from assistive technology", () => {
    const { container } = render(<BrandMark height={32} />);
    const svg = container.querySelector("svg");
    expect(svg?.getAttribute("aria-hidden"), "the link or heading beside it names the product").toBe("true");
    expect(svg?.classList.contains("brand-mark")).toBe(true);
    expect(svg?.getAttribute("height")).toBe("32");
    expect(svg?.getAttribute("width"), "the dial is wider than it is tall").toBe("46");
    expect(svg?.querySelectorAll("path.brand-mark-dial")).toHaveLength(3);
    expect(svg?.querySelectorAll("path.brand-mark-needle")).toHaveLength(2);
  });

  it("is also the tab icon", () => {
    const favicon = readFileSync(resolve(import.meta.dirname, "../../public/favicon.svg"), "utf8");
    expect(favicon, "the favicon is the same winking dial").toContain('aria-label="Persona Score winking dial"');
  });
});
