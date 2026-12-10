/**
 * Screens that load when they are first opened. Each module's `screens.ts` registers its screens through
 * `lazyScreen`, so a screen's code (and libraries only it uses) sits in its own chunk instead of the bundle every
 * visitor downloads first, including the sign-in page's. `ScreenSuspense` is the boundary the routes put around a
 * screen while its chunk arrives.
 */
import { createElement, Suspense, use, type ComponentType, type FunctionComponent, type ReactNode } from "react";
import { Loading } from "@/general/frontend/ui/layout/States";
import "./navigation.css";

/** A lazily loaded screen: renders like any component, and `preload` fetches its code ahead of the first render. */
export type LazyScreen = FunctionComponent & {
  /** Starts loading the screen's code (once; later calls share the load) and resolves when it is ready. */
  preload(): Promise<unknown>;
};

/**
 * A component that loads the named export of a module on first render. Our screens are named exports (one module
 * may hold a screen and its helpers), so React.lazy, which wants a default export and always suspends on its first
 * render even when the code is loaded, is not used. Instead the load is cached here and marked fulfilled when it
 * settles (the status fields React documents for `use`), so a preloaded or revisited screen renders at once.
 * `load` must be an arrow around a literal `import("./path")`: Vite only splits imports it can see.
 */
export function lazyScreen<M extends Record<string, unknown>>(
  load: () => Promise<M>,
  name: keyof M & string,
): LazyScreen {
  let loading: Promise<ComponentType> | undefined;
  const preload = (): Promise<ComponentType> => {
    if (!loading) {
      const tracked: Promise<ComponentType> = load().then((module) => {
        const component = module[name];
        // A renamed export would otherwise fail later as "element type is invalid", far from its cause.
        if (typeof component !== "function" && typeof component !== "object") {
          throw new TypeError(`lazyScreen: the module has no component export "${name}".`);
        }
        const screen = component as ComponentType;
        // The status fields React's `use` reads, set before the promise resolves to its awaiters, so `use` sees it
        // settled from then on and renders without suspending.
        const fields = tracked as unknown as { status: string; value: ComponentType };
        fields.status = "fulfilled";
        fields.value = screen;
        return screen;
      });
      loading = tracked;
    }
    return loading;
  };
  function Screen() {
    // createElement rather than JSX: the component is the loaded module's, fixed once loaded, not one made here.
    return createElement(use(preload()));
  }
  Screen.displayName = `Lazy(${name})`;
  return Object.assign(Screen, { preload });
}

/** True for a component registered through `lazyScreen`. */
export function isLazyScreen(component: unknown): component is LazyScreen {
  return typeof component === "function" && typeof (component as Partial<LazyScreen>).preload === "function";
}

/**
 * Shows the page's loading state while a lazily loaded screen arrives; immediate for one already loaded. The
 * wrapper plays the screen's entrance (a short fade, in navigation.css) each time it mounts, which the routes
 * arrange to happen once per screen opened, not on every change of its parameters.
 */
export function ScreenSuspense({ children, fallback }: { children: ReactNode; fallback?: ReactNode }) {
  return (
    <div className="screen-enter">
      <Suspense fallback={fallback ?? <Loading compact />}>{children}</Suspense>
    </div>
  );
}
