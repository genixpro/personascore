// @module-tag unit
/**
 * The screen registry: the modules' screens are joined into one list, and two screens can never claim one name or
 * one address.
 */
import { describe, expect, it } from "vitest";
import { collectScreens, SCREENS } from "./registry";
import type { ScreenEntry } from "./types";

/** A registration with a component that renders nothing; only its id and path matter here. */
const entry = (id: string, path: string): ScreenEntry => ({ id, path, component: () => null });

describe("collectScreens", () => {
  it("joins every module's screens, in the order the modules are given", () => {
    const screens = collectScreens([entry("a", "/a"), entry("b", "/b")], [entry("c", "/c")]);
    expect(
      screens.map((s) => s.id),
      "all three screens, the first module's first",
    ).toEqual(["a", "b", "c"]);
  });

  it("refuses a screen id registered twice", () => {
    expect(() => collectScreens([entry("a", "/a")], [entry("a", "/other")]), "a duplicate id must throw").toThrow(
      /"a" is registered twice/,
    );
  });

  it("refuses two screens at one address, which the router would resolve by silently hiding one", () => {
    expect(() => collectScreens([entry("a", "/same")], [entry("b", "/same")]), "a duplicate path must throw").toThrow(
      /Two screens are registered at "\/same"/,
    );
  });
});

describe("SCREENS", () => {
  it("holds the workspace's screens, then a project's personas, scoring and improvement, then its overview", () => {
    expect(
      SCREENS.map((s) => s.path),
      "each module's addresses, in the order the modules are registered",
    ).toEqual([
      "/",
      "/w/:workspace",
      "/w/:workspace/settings/api-keys",
      "/w/:workspace/settings/agent-connections",
      "/agent-consent",
      "/cli-login",
      "/account/terminals",
      "/w/:workspace/settings/members",
      "/invite/:token",
      "/w/:workspace/judges",
      "/w/:workspace/judges/:judge/:step?",
      "/w/:workspace/billing",
      "/directory",
      "/directory/:key",
      "/directory/review",
      "/p/:project/personas/:persona/share",
      "/p/:project/personas",
      "/p/:project/personas/new/:step?",
      "/p/:project/personas/committees/:committee",
      "/p/:project/personas/:persona",
      "/p/:project/scorecards",
      "/p/:project/scorecards/new/:step?",
      "/p/:project/scorecards/:card",
      "/p/:project/scores",
      "/p/:project/scores/:run",
      "/p/:project/improve",
      "/p/:project/improve/new/:step?",
      "/p/:project/improve/:improvement",
      "/p/:project/improve/optimize/:rest?/:step?",
      "/p/:project",
    ]);
  });
});
