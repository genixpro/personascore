// @vitest-environment jsdom
// @module-tag unit
// @module-tag dom
/**
 * Lazily loaded screens: a screen's code arrives on first use, the page shows its loading state meanwhile, and a
 * screen whose code is already loaded renders at once, without a loading flash.
 */
import { cleanup, render, screen } from "@testing-library/react";
import type { ComponentType } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { isLazyScreen, lazyScreen, ScreenSuspense } from "./lazyScreen";

/** A module with a named screen export, as a screen's own file is. */
const module = { Hello: () => <h1>Hello</h1>, helper: 42 };

// Each test renders into a fresh page; Vitest does not run Testing Library's automatic cleanup here.
afterEach(() => cleanup());

describe("lazyScreen", () => {
  it("shows the page's loading state while the screen's code is on its way", () => {
    // Never resolves: the screen stays loading. React's retry once the code arrives is its own Suspense behaviour,
    // checked in the browser rather than here; the preloaded case below is the one our code decides.
    const Hello = lazyScreen(() => new Promise<typeof module>(() => {}), "Hello");
    render(
      <ScreenSuspense>
        <Hello />
      </ScreenSuspense>,
    );
    expect(screen.getByRole("status"), "the page's loading state while the code is on its way").toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Hello" }), "no screen before its code").toBeNull();
  });

  it("renders a preloaded screen on its first render, with no loading state", async () => {
    const Hello = lazyScreen(() => Promise.resolve(module), "Hello");
    await Hello.preload();
    render(
      <ScreenSuspense>
        <Hello />
      </ScreenSuspense>,
    );
    expect(screen.queryByRole("status"), "no loading flash for code already loaded").toBeNull();
    expect(screen.getByRole("heading", { name: "Hello" }), "the screen, synchronously").toBeTruthy();
  });

  it("loads a screen's code once, however often it is preloaded or rendered", async () => {
    const load = vi.fn<() => Promise<typeof module>>(() => Promise.resolve(module));
    const Hello = lazyScreen(load, "Hello");
    await Promise.all([Hello.preload(), Hello.preload()]);
    render(<Hello />);
    expect(load, "one import per screen").toHaveBeenCalledTimes(1);
  });

  it("names the missing export when a screen is registered under a name its module lacks", async () => {
    const Missing = lazyScreen(() => Promise.resolve(module), "helper");
    await expect(Missing.preload(), "a non-component export is refused with its name").rejects.toThrow(
      /no component export "helper"/,
    );
  });

  it("tells lazily loaded screens from plain components", () => {
    expect(isLazyScreen(lazyScreen(() => Promise.resolve(module), "Hello")), "a lazy screen").toBe(true);
    expect(isLazyScreen(module.Hello), "a plain component").toBe(false);
    const none: ComponentType | undefined = undefined;
    expect(isLazyScreen(none), "no component").toBe(false);
  });
});
