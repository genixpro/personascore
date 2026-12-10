// @module-tag unit
/**
 * The kit rule (kit.ts): what it catches, what it lets through, and that every page in every module follows it.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { kitViolations } from "./kit";

const app = resolve(import.meta.dirname, "../../..");
const kit = resolve(app, "general/frontend/ui");

/** Every .tsx file in a module's frontend/ layer, except the kit itself and tests. */
function pageSources(): string[] {
  const found: string[] = [];
  const walk = (dir: string) => {
    for (const name of readdirSync(dir)) {
      if (name === "node_modules" || name.startsWith(".")) continue;
      const path = join(dir, name);
      if (statSync(path).isDirectory()) walk(path);
      else if (
        name.endsWith(".tsx") &&
        !name.endsWith("_test.tsx") &&
        path.includes("/frontend/") &&
        !path.startsWith(kit + "/")
      )
        found.push(path);
    }
  };
  walk(app);
  return found;
}

describe("the UI kit rule", () => {
  it("catches raw controls, direct React Aria imports and react-router links", () => {
    expect(kitViolations('<button type="button">Go</button>'), "a raw button").toHaveLength(1);
    expect(kitViolations("<textarea rows={3} />"), "a raw text area").toHaveLength(1);
    expect(kitViolations("<details open>"), "a raw disclosure").toHaveLength(1);
    expect(kitViolations('import { Button } from "react-aria-components";'), "a React Aria import").toHaveLength(1);
    expect(kitViolations('import { NavLink, useParams } from "react-router";'), "a router link").toHaveLength(1);
  });

  it("catches hand-made page frames, headers, cards, notices and state boxes", () => {
    expect(kitViolations('<div className="page">'), "a hand-made page frame").toHaveLength(1);
    expect(kitViolations('<div className="page-head">'), "a hand-made screen header").toHaveLength(1);
    expect(kitViolations('<section className="card summary">'), "a card with a class of its own").toHaveLength(1);
    expect(kitViolations('<p className="banner" role="status">'), "a hand-made notice").toHaveLength(1);
    expect(kitViolations('<div className="state state-error state-compact">'), "a hand-made error box").toHaveLength(1);
    expect(kitViolations('<nav className="section-tabs">'), "a hand-made row of section tabs").toHaveLength(1);
    expect(kitViolations('<a className="section-tab current">'), "a hand-made section tab").toHaveLength(1);
    expect(kitViolations('<nav className="section-nav">'), "the old name of the section row").toHaveLength(1);
  });

  it("routes job progress and skeleton decoration through the accessible kit", () => {
    expect(kitViolations("<progress value={done} />")).toHaveLength(1);
    expect(kitViolations('<div className="state-skeleton-line" />')).toHaveLength(1);
    expect(kitViolations('<Loading label="Loading details" />')).toEqual([]);
  });

  it("allows classes that only start like the kit's", () => {
    // `page-body`, `cards`, `statement` and `report-banner` are a screen's own classes, not the kit's. A failure
    // lists the sources that were wrongly caught.
    const ok = [
      '<div className="page-body">',
      '<ul className="cards">',
      '<p className="statement">',
      '<div className="report-banner">',
      '<div className="personas">',
      '<section className="section-head">',
    ];
    const caught = ok.filter((source) => kitViolations(source).length > 0);
    expect(caught, "classes that only start like the kit's must pass").toEqual([]);
  });

  it("allows the kit's own components, type imports and router hooks", () => {
    expect(kitViolations('<Button variant="pri">Go</Button>'), "the kit's Button").toEqual([]);
    expect(kitViolations('import type { Key } from "react-aria-components";'), "a type-only import").toEqual([]);
    expect(kitViolations('import { Navigate, useParams } from "react-router";'), "router hooks").toEqual([]);
    expect(kitViolations("<ButtonGroup />"), "a component whose name starts like a raw tag").toEqual([]);
  });

  // Scans every module's real page sources for the rule, so it is a policy test; the two above are pure logic.
  it("is followed by every page", { tags: ["policy"] }, () => {
    const sources = pageSources();
    // The app shell and the workspace screens at the least: an empty list would mean the walk found nothing to check.
    expect(sources.length, "the walk should find the pages outside the kit").toBeGreaterThan(3);
    const broken = sources
      .map((path) => ({ path: relative(app, path), problems: kitViolations(readFileSync(path, "utf8")) }))
      .filter((f) => f.problems.length > 0);
    expect(broken, "every page outside ui/ must build its controls and frames from the kit").toEqual([]);
  });
});
