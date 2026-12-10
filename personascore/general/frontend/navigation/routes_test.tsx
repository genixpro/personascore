// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The routes built from screen registrations: each screen answers at its own address, with its URL parameters, and
 * fades in when it opens without losing its state when only its parameters change.
 */
import { screen } from "@testing-library/react";
import { useState } from "react";
import { Link, Routes, useParams } from "react-router";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { screenRoutes } from "./routes";
import type { ScreenEntry } from "./types";

/** A screen that shows the organisation in its address, as a real screen would read it. */
function OrgScreen() {
  return <h1>Organisation {useParams().org}</h1>;
}

/** A screen with state of its own and links to another organisation and to another screen. */
function CountingScreen() {
  const [count, setCount] = useState(0);
  return (
    <>
      <h1>Organisation {useParams().org}</h1>
      <button type="button" onClick={() => setCount(count + 1)}>
        Counted {count}
      </button>
      <Link to="/c/org_2">Next organisation</Link>
      <Link to="/">Home</Link>
    </>
  );
}

const SCREENS: readonly ScreenEntry[] = [
  { id: "home", path: "/", component: () => <h1>Home</h1> },
  { id: "counting", path: "/c/:org", component: CountingScreen },
  { id: "org", path: "/o/:org", component: OrgScreen },
];

describe("screenRoutes", () => {
  it("shows the screen registered at the current address, with its parameters", () => {
    renderWithProviders(<Routes>{screenRoutes(SCREENS)}</Routes>, { path: "/o/org_1" });
    expect(
      screen.getByRole("heading").textContent,
      "the screen at /o/:org renders with the organisation from the address",
    ).toBe("Organisation org_1");
  });

  it("shows nothing of a screen at another address", () => {
    renderWithProviders(<Routes>{screenRoutes(SCREENS)}</Routes>, { path: "/" });
    expect(screen.getByRole("heading").textContent, "only the home screen answers at /").toBe("Home");
  });

  it("opens each screen in a fresh entrance wrapper, so every new screen fades in", async () => {
    const { user } = renderWithProviders(<Routes>{screenRoutes(SCREENS)}</Routes>, { path: "/c/org_1" });
    const first = screen.getByRole("heading").closest(".screen-enter");
    expect(first, "the screen sits in the element that plays the entrance").not.toBeNull();
    await user.click(screen.getByRole("link", { name: "Home" }));
    const second = screen.getByRole("heading").closest(".screen-enter");
    expect(second, "the next screen has its own entrance too").not.toBeNull();
    expect(second, "a new element, so its entrance animation plays again").not.toBe(first);
  });

  it("keeps a screen and its state when only the address's parameters change", async () => {
    const { user } = renderWithProviders(<Routes>{screenRoutes(SCREENS)}</Routes>, { path: "/c/org_1" });
    const wrapper = screen.getByRole("heading").closest(".screen-enter");
    await user.click(screen.getByRole("button", { name: "Counted 0" }));
    await user.click(screen.getByRole("link", { name: "Next organisation" }));
    expect(screen.getByRole("heading").textContent).toBe("Organisation org_2");
    expect(screen.getByRole("button").textContent, "a wizard's step or a tab must not reset the screen").toBe(
      "Counted 1",
    );
    expect(screen.getByRole("heading").closest(".screen-enter"), "no second entrance on the same screen").toBe(wrapper);
  });
});
