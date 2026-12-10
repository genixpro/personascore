/**
 * Routes built from the registered screens (see registry.ts). The screens are passed in rather than imported:
 * this file is platform and must not import the composed list, which is wiring.
 */
import { Route } from "react-router";
import { ScreenSuspense } from "./lazyScreen";
import type { ScreenEntry } from "./types";

/**
 * One route per screen, at its registered path, to place inside a `<Routes>` or under a layout `<Route>`. Each
 * screen sits in a `ScreenSuspense`, so the page's loading state shows while a screen's code arrives. Returned as
 * an array because react-router reads only `<Route>` elements among a route's children, not components that
 * render them; each needs a key for the same reason.
 *
 * The element carries the screen's id as its key too. Every route's element sits at the same place under the
 * outlet, so without it React would keep the wrapper when one screen replaces another and its entrance would not
 * play. Only a change of screen remounts it: the same screen at new parameters (a wizard's step, another persona)
 * keeps its element and its state.
 */
export function screenRoutes(screens: readonly ScreenEntry[]) {
  return screens.map((s) => {
    const Screen = s.component;
    const Pending = s.pending;
    return (
      <Route
        key={s.id}
        path={s.path}
        element={
          <ScreenSuspense key={s.id} fallback={Pending && <Pending />}>
            <Screen />
          </ScreenSuspense>
        }
      />
    );
  });
}
