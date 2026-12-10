/** Rendering helpers for component tests. Helpers only, no tests of its own. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, type RenderResult } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach } from "vitest";
import { AppProviders } from "./layout/AppProviders";

/** A query client for tests: no retries, nothing collected while the test runs. */
export function newQueryClient(): QueryClient {
  // retry: false so a failing query shows its error at once instead of after the app's retries; gcTime Infinity so
  // data a test put in the cache is not garbage-collected mid-test; staleTime Infinity so seeded data is not
  // refetched from a server the test does not have.
  return new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity, staleTime: Infinity } } });
}

// Vitest runs without globals, so Testing Library cannot unmount between tests by itself.
afterEach(() => cleanup());

/**
 * Renders a component the way the app does: a fresh query client, a router at `path`, and the
 * kit's providers. Use in a `_test.tsx` file that starts with `// @vitest-environment jsdom`.
 * `route` is the pattern the element is mounted at, for components that read URL parameters.
 * Pass a `queryClient` from `newQueryClient()` with data already set to render without a server.
 */
export function renderWithProviders(
  ui: ReactElement,
  {
    path = "/",
    route = "*",
    queryClient = newQueryClient(),
  }: { path?: string; route?: string; queryClient?: QueryClient } = {},
): RenderResult & { user: ReturnType<typeof userEvent.setup>; queryClient: QueryClient } {
  // Set up before rendering, as Testing Library recommends, so every interaction goes through one user session.
  const user = userEvent.setup();
  const result = render(
    <QueryClientProvider client={queryClient}>
      {/* MemoryRouter: no browser address bar in jsdom; the test sets the starting URL. */}
      <MemoryRouter initialEntries={[path]}>
        <AppProviders>
          <Routes>
            <Route path={route} element={ui} />
          </Routes>
        </AppProviders>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...result, user, queryClient };
}
