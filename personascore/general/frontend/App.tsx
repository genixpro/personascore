/**
 * The app's root component: the query cache, the router, the UI kit's providers, sign-in, and the route tree.
 * Screens are not listed here; each module registers its own and navigation/registry.ts collects them.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense, useEffect, useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router";
import { AuthProvider } from "@/general/frontend/auth/AuthProvider";
import { ApiError } from "@/general/frontend/backend_api/client";
import { AddressOutlet, BrowserAddresses } from "@/general/frontend/navigation/addresses";
import { SCREENS } from "@/general/frontend/navigation/registry";
import { screenRoutes } from "@/general/frontend/navigation/routes";
import { PRODUCT_NAME } from "@/general/frontend/product";
import { Link } from "@/general/frontend/ui/controls/Link";
import { AppProviders } from "@/general/frontend/ui/layout/AppProviders";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Shell } from "@/general/frontend/ui/layout/Shell";
import { Empty } from "@/general/frontend/ui/layout/States";
import { WorkspaceNav } from "@/workspace/frontend/WorkspaceNav";
import { ProjectNav } from "./ProjectNav";

/** The UI kit gallery (/__ui): built into the development server only, never into the release. */
const Gallery = import.meta.env.DEV
  ? lazy(() => import("@/general/frontend/ui/gallery/Gallery").then((m) => ({ default: m.Gallery })))
  : null;

/** Create the root cache once per mounted application, so two apps on one page (tests) never share data. */
export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // Data counts as fresh for 30 s, so moving between screens reuses it. Freshness comes from the live event
        // stream (backend_api/live.ts) or explicit polling, so a refetch on every tab focus is turned off too.
        staleTime: 30_000,
        refetchOnWindowFocus: false,
        // A 4xx is an answer, not a blip: show it rather than asking again.
        // Anything else (status 0: unreachable, 5xx) is retried twice before the error is shown.
        retry: (failures, error) =>
          !(error instanceof ApiError && error.status >= 400 && error.status < 500) && failures < 2,
      },
    },
  });
}

/** The page for an address no route matches, inside the app's frame so the navigation stays usable. */
function NotFound() {
  useEffect(() => {
    document.title = `Not found · ${PRODUCT_NAME}`;
  }, []);
  return (
    <Page>
      <Empty
        title="There is nothing at this address"
        action={
          <Link button="sec" size="sm" href="/">
            Go to projects
          </Link>
        }
      >
        The link may be out of date.
      </Empty>
    </Page>
  );
}

/**
 * The route tree: the gallery (development only), then every registered screen inside the app's frame. Rendered
 * inside AuthProvider, so nothing below it runs before there is a session to call the API with.
 */
function AppRoutes() {
  return (
    <Routes>
      {Gallery && (
        <Route
          path="__ui"
          element={
            <Suspense fallback={null}>
              <Gallery />
            </Suspense>
          }
        />
      )}
      {/* The shell is part of the UI kit, which may not import a module, so the links are handed in: the
          workspace's, then the open project's own. */}
      <Route
        element={
          <BrowserAddresses>
            <Shell
              nav={
                <>
                  <ProjectNav />
                  <WorkspaceNav />
                </>
              }
            />
          </BrowserAddresses>
        }
      >
        <Route element={<AddressOutlet />}>
          {screenRoutes(SCREENS)}
          <Route path="*" element={<NotFound />} />
        </Route>
      </Route>
    </Routes>
  );
}

/** The whole app. Providers are ordered by what each needs: sign-in reads the query cache and the kit's router. */
export function App() {
  const [queryClient] = useState(createQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppProviders>
          <AuthProvider>
            <AppRoutes />
          </AuthProvider>
        </AppProviders>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
