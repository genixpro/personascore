import type { ReactNode } from "react";
import { I18nProvider, RouterProvider } from "react-aria-components";
import { useHref, useNavigate, type NavigateOptions } from "react-router";

// Module augmentation: tells React Aria that a link's `routerOptions` are react-router's NavigateOptions, so
// options such as `replace` type-check on kit links and reach `navigate` below.
declare module "react-aria-components" {
  interface RouterConfig {
    routerOptions: NavigateOptions;
  }
}

/** Preserve absolute destinations that react-router would otherwise resolve as application paths. */
function useLinkHref(href: string): string {
  // Resolve on every render to keep hook order stable when a link switches between documents.
  const appHref = useHref(href);
  return /^https?:\/\//i.test(href) ? href : appHref;
}

/**
 * What every kit component needs from the app: in-app links (Link, Row, Tab, TreeItem with an
 * `href`) navigate through react-router instead of reloading the page, and dates and numbers
 * follow the same locale as `format.ts`. Must sit inside the router.
 */
export function AppProviders({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  return (
    // React Aria calls `useHref` as a hook during its own render, which is what it is for.
    // oxlint-disable-next-line react/rules-of-hooks
    <RouterProvider navigate={(to, options) => void navigate(to, options)} useHref={useLinkHref}>
      {/* en-GB to match format.ts, which formats dates with toLocaleDateString("en-GB") (day before month). */}
      <I18nProvider locale="en-GB">{children}</I18nProvider>
    </RouterProvider>
  );
}
