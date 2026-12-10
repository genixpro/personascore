// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The app's frame: the product's name, the navigation the app hands in, the signed-in user with a menu holding the
 * theme switch and sign-out, and the matched screen in the main column. The session is a stand-in set per test, so nothing signs in.
 */
import { screen, within } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { NavItem } from "@/general/frontend/ui/controls/Link";
import { Shell } from "./Shell";
import { stubLayoutApis } from "./shell_testing";

/** The session the sidebar reads, replaced per test: signed in through Firebase, or the local dev user. */
const session = vi.hoisted(() => ({
  current: { mode: "firebase", user_id: "u1", email: "ada@example.com", signOut: null } as {
    mode: "dev" | "firebase";
    user_id: string;
    email: string;
    signOut: (() => Promise<void>) | null;
  },
}));
vi.mock("@/general/frontend/auth/AuthProvider", () => ({ useSession: () => session.current }));

beforeEach(() => {
  stubLayoutApis();
  session.current = {
    mode: "firebase",
    user_id: "u1",
    email: "ada@example.com",
    signOut: vi.fn<() => Promise<void>>(() => Promise.resolve()),
  };
});

/** Render the frame around one screen at `/`, with one navigation link handed in. */
function renderShell() {
  const result = renderWithProviders(
    <Routes>
      <Route
        element={
          <Shell
            nav={
              <NavItem href="/w/workspace_1" className="side-link">
                Projects
              </NavItem>
            }
          />
        }
      >
        <Route index element={<p>The screen</p>} />
      </Route>
    </Routes>,
  );
  // The sidebar in place (the drawer's copy is only rendered while the drawer is open).
  return { ...result, side: within(screen.getByRole("complementary")) };
}

describe("Shell", () => {
  it("shows the product's name as a link home, and the app's navigation", () => {
    const { side } = renderShell();
    const brand = side.getByRole("link", { name: "Persona Score, home" });
    expect(brand.textContent, "the product's name is in the header").toBe("Persona Score");
    expect(brand.getAttribute("href"), "it links to the app's root").toBe("/");
    expect(brand.querySelector("svg.brand-mark"), "the brand shows the winking dial logo").not.toBeNull();
    const nav = side.getByRole("navigation", { name: "Main" });
    expect(
      within(nav).getByRole("link", { name: "Projects" }).getAttribute("href"),
      "the links handed in are rendered in the sidebar's navigation",
    ).toBe("/w/workspace_1");
  });

  it("renders the matched screen in the main column, which the skip link targets", () => {
    renderShell();
    const main = screen.getByRole("main");
    expect(within(main).getByText("The screen"), "the route's screen is inside <main>").toBeTruthy();
    expect(
      screen.getByRole("link", { name: "Skip to main content" }).getAttribute("href"),
      "the skip link points at the main column's id",
    ).toBe(`#${main.id}`);
  });

  it("names the signed-in user and signs them out from the account menu", async () => {
    const { side, user } = renderShell();
    expect(side.getByText("ada@example.com"), "the sidebar names the signed-in user").toBeTruthy();
    await user.click(side.getByRole("button", { name: "Account menu" }));
    await user.click(screen.getByRole("menuitem", { name: "Sign out" }));
    expect(session.current.signOut, "the session's sign-out was called once").toHaveBeenCalledTimes(1);
  });

  it("offers no sign-out for the local dev user, and says why", async () => {
    session.current = { mode: "dev", user_id: "dev", email: "dev@example.com", signOut: null };
    const { side, user } = renderShell();
    expect(side.getByText("dev@example.com"), "the local user is named").toBeTruthy();
    await user.click(side.getByRole("button", { name: "Account menu" }));
    expect(screen.queryByRole("menuitem", { name: "Sign out" }), "there is no session to end").toBeNull();
    expect(side.getByText(/^Local/).textContent, "the tag explains itself to screen readers").toContain(
      "no sign-in is needed",
    );
  });

  it("switches between the light and dark theme from the account menu", async () => {
    const { side, user } = renderShell();
    await user.click(side.getByRole("button", { name: "Account menu" }));
    await user.click(screen.getByRole("menuitem", { name: "Switch to dark theme" }));
    expect(document.documentElement.getAttribute("data-ps-theme"), "the page is now dark").toBe("dark");
    await user.click(side.getByRole("button", { name: "Account menu" }));
    await user.click(screen.getByRole("menuitem", { name: "Switch to light theme" }));
    // Light is the default, expressed as no attribute at all (tokens.css only redefines colours under "dark").
    expect(document.documentElement.hasAttribute("data-ps-theme"), "and light again").toBe(false);
  });

  it("opens the same sidebar as a menu from the top bar, for narrow screens", async () => {
    const { user } = renderShell();
    const opener = screen.getByRole("button", { name: "Menu" });
    expect(opener.textContent, "drawn as the three bars, not as the word").toBe("");
    await user.click(opener);
    const menu = within(await screen.findByRole("dialog", { name: "Menu" }));
    expect(menu.getByRole("link", { name: "Projects" }), "the menu holds the navigation").toBeTruthy();
    await user.click(menu.getByRole("button", { name: "Close menu" }));
    expect(screen.queryByRole("dialog", { name: "Menu" }), "its close button closes it").toBeNull();
  });
});
