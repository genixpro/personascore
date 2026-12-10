/**
 * What the app's frame (Shell) needs from a browser that jsdom does not provide: jsdom lays nothing out, and the
 * shell watches the window's width and its top bar's height. Helpers only, no tests of its own.
 */
import { vi } from "vitest";

/** Install stand-ins for `matchMedia` and `ResizeObserver`. Call in `beforeEach` of a test that renders Shell. */
export function stubLayoutApis(): void {
  window.matchMedia = vi.fn<(query: string) => MediaQueryList>((query: string) => {
    // Only what the shell uses; the deprecated addListener/removeListener are left out on purpose. `matches` is
    // false: the window never counts as narrow, so the sidebar is shown in place.
    const list = {
      matches: false,
      media: query,
      onchange: null,
      addEventListener: vi.fn<() => void>(),
      removeEventListener: vi.fn<() => void>(),
      dispatchEvent: () => false,
    };
    return list as unknown as MediaQueryList;
  });
  // Nothing ever resizes in jsdom, so an observer that never reports is a faithful stand-in.
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
}
