/**
 * Renders registered screens the way the app does: their routes from the registrations, inside the kit's
 * providers, with the current address shown so a test can check where a link, a redirect or a form went.
 * Use in a `_test.tsx` file that starts with `// @vitest-environment jsdom`. Helpers only, no tests of its own.
 */
import { screen as dom } from "@testing-library/react";
import type { QueryClient } from "@tanstack/react-query";
import { Route, Routes, useLocation } from "react-router";
import { newQueryClient, renderWithProviders } from "@/general/frontend/ui/testing";
import { isLazyScreen } from "./lazyScreen";
import { screenRoutes } from "./routes";
import type { ScreenEntry } from "./types";

/** Shows the current address, so a test can check where a link or redirect went. */
function Where() {
  const { pathname, search } = useLocation();
  return <output aria-label="Address">{pathname + search}</output>;
}

/**
 * Render `screens` with the app at `path`. An address none of them answers at shows only the address. Pass a
 * `queryClient` from `newQueryClient()` with data already set to render without a server.
 */
export async function renderScreens(
  screens: readonly ScreenEntry[],
  path: string,
  { queryClient = newQueryClient() }: { queryClient?: QueryClient } = {},
) {
  // Screens load lazily (lazyScreen.tsx). Their code is loaded first, so the screen's first render is its own and
  // tests can query it synchronously; its data may still be loading, which tests await.
  await Promise.all(
    screens
      .map((s) => s.component)
      .filter(isLazyScreen)
      .map((s) => s.preload()),
  );
  const result = renderWithProviders(
    <>
      <Routes>
        {screenRoutes(screens)}
        {/* Anywhere else: nothing but the address below, to check where a navigation went. */}
        <Route path="*" element={null} />
      </Routes>
      <Where />
    </>,
    { path, queryClient },
  );
  return { ...result, address: () => dom.getByLabelText("Address").textContent ?? "" };
}
