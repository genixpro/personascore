/** The app frame around every signed-in screen: the sidebar (a drawer on narrow screens) and the main column. */
import { IconButton } from "@/general/frontend/ui/controls/IconButton";
import { BrandMark } from "@/general/frontend/ui/display/BrandMark";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Outlet, useLocation } from "react-router";
import { PRODUCT_NAME } from "@/general/frontend/product";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Drawer } from "@/general/frontend/ui/overlays/Drawer";
import { SideNav } from "./SideNav";
import { useTheme } from "./theme";
import "./Page.css";
import "./Shell.css";

/** Below this width the sidebar is a drawer opened from the top bar (matches Shell.css). */
const NARROW = "(max-width: 900px)";

/**
 * App frame: a left sidebar with the product's name, the app's navigation and the signed-in user. On narrow
 * screens a slim top bar has a Menu button that opens the same sidebar as a modal drawer. The matched route's
 * screen renders in the main column.
 *
 * `nav` is the app's navigation links (kit `NavItem`s with the class `side-link`). It is a slot rather than an
 * import because the links belong to the modules, which sit above the UI kit's layer; App.tsx wires them in.
 */
export function Shell({ nav }: { nav?: ReactNode }) {
  const [theme, toggleTheme] = useTheme();
  const location = useLocation();

  const [navOpen, setNavOpen] = useState(false);
  // Going to another page closes the menu.
  // Adjusting state during render (React's documented alternative to an effect) closes the drawer in the same
  // render as the navigation, with no frame where it is still open:
  // https://react.dev/learn/you-might-not-need-an-effect
  const [navPath, setNavPath] = useState(location.pathname);
  if (navPath !== location.pathname) {
    setNavPath(location.pathname);
    setNavOpen(false);
  }
  const mainRef = useRef<HTMLElement>(null);
  const lastPath = useRef(location.pathname);
  useEffect(() => {
    if (lastPath.current === location.pathname) return;
    lastPath.current = location.pathname;
    // The drawer closes on this render. Leave time for it to release focus, and keep any focus the new screen set.
    const frame = requestAnimationFrame(() => {
      const main = mainRef.current;
      if (main && !main.contains(document.activeElement)) main.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(frame);
  }, [location.pathname]);
  // Widening the window past the breakpoint shows the sidebar in place, so the drawer goes.
  useEffect(() => {
    const query = window.matchMedia(NARROW);
    const onChange = () => {
      if (!query.matches) setNavOpen(false);
    };
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);

  // Sticky panels sit below the top bar, which only exists on narrow screens.
  const topbarRef = useRef<HTMLElement>(null);
  // Published as the CSS variable --app-header-h (0px by default in app.css; the top bar is display: none on wide
  // screens, so offsetHeight is 0 there). A layout effect, so the value is set before the first paint and nothing
  // jumps.
  useLayoutEffect(() => {
    const el = topbarRef.current;
    if (!el) return;
    const apply = () => document.documentElement.style.setProperty("--app-header-h", `${el.offsetHeight}px`);
    apply();
    // ResizeObserver catches the bar's own height changing (its contents wrapping); the window listener re-measures
    // on every window resize as well, including across the breakpoint.
    const ro = new ResizeObserver(apply);
    ro.observe(el);
    window.addEventListener("resize", apply);
    return () => {
      ro.disconnect();
      window.removeEventListener("resize", apply);
    };
  }, []);

  // The same sidebar contents twice: in place on wide screens, and in the drawer (with a close button) on narrow.
  const sideNav = (onClose?: () => void) => (
    <SideNav theme={theme} onToggleTheme={toggleTheme} onClose={onClose}>
      {nav}
    </SideNav>
  );

  return (
    <>
      {/* First in tab order, so keyboard users can jump past the sidebar to <main> (tabIndex -1 makes it
          focusable). */}
      <a className="skip-link" href="#main">
        Skip to main content
      </a>

      <header className="app-topbar" ref={topbarRef}>
        <IconButton glyph="menu" label="Menu" aria-expanded={navOpen} onPress={() => setNavOpen(true)} />
        <Link href="/" className="brand" aria-label={`${PRODUCT_NAME}, home`}>
          <BrandMark height={32} />
          {PRODUCT_NAME}
        </Link>
      </header>
      <Drawer isOpen={navOpen} onOpenChange={setNavOpen} aria-label="Menu">
        {sideNav(() => setNavOpen(false))}
      </Drawer>

      <aside className="app-side">{sideNav()}</aside>

      <main id="main" tabIndex={-1} className="app-main" ref={mainRef}>
        <Outlet />
      </main>
    </>
  );
}
