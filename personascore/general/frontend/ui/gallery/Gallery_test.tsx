// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The gallery shows the whole kit: every component has examples beside it, and every example renders in both
 * themes without React reporting an error.
 */
import { existsSync, readdirSync } from "node:fs";
import { join, relative } from "node:path";
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { anchor } from "./examples";
import { exampleSets, Gallery } from "./Gallery";

const kit = join(import.meta.dirname, "..");

// Kit files that are not components to show: the app frame needs a signed-in session and a router outlet, the
// providers and helpers render nothing of their own, and the gallery shows itself.
const NOT_SHOWN = new Set([
  "layout/AppProviders.tsx",
  "layout/Shell.tsx",
  "layout/SideNav.tsx",
  "testing.tsx",
  "gallery/Gallery.tsx",
]);

function componentFiles(dir = kit): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return componentFiles(path);
    const rel = relative(kit, path);
    const isComponent = entry.name.endsWith(".tsx") && !/_test\.tsx$|\.examples\.tsx$/.test(entry.name);
    return isComponent && !NOT_SHOWN.has(rel) ? [rel] : [];
  });
}

afterEach(() => vi.restoreAllMocks());

/** Render the gallery at its development route, as App.tsx does. */
function renderGallery() {
  return renderWithProviders(<Gallery />, { path: "/__ui" });
}

describe("the UI kit gallery", () => {
  // Walks the real kit folder for a rule (every component has examples), so it is a policy test.
  it("has examples for every kit component", { tags: ["policy"] }, () => {
    const files = componentFiles();
    const missing = files.filter((rel) => !existsSync(join(kit, rel.replace(/\.tsx$/, ".examples.tsx"))));
    expect(missing).toEqual([]);
  });

  // Mounting every kit example together exercises the full gallery on slower CI runners.
  it("renders every example in both themes without a React error", { timeout: 20000 }, () => {
    const errors = vi.spyOn(console, "error");
    renderGallery();
    const sets = exampleSets();
    expect(sets.length).toBeGreaterThan(15);
    // Compared as records, so a failure names the component.
    const seen = sets.map((set) => {
      const section = document.querySelector(`#${anchor(set)}`);
      return {
        component: set.component,
        frames: section?.querySelectorAll(".gallery-frame").length ?? 0,
        dark: section?.querySelectorAll('.gallery-frame[data-ps-theme="dark"]').length ?? 0,
      };
    });
    expect(seen).toEqual(
      sets.map((set) => ({ component: set.component, frames: set.examples.length * 2, dark: set.examples.length })),
    );
    expect(errors).not.toHaveBeenCalled();
  });

  it("links every component from the index", { timeout: 20000 }, () => {
    renderGallery();
    const index = screen.getByRole("navigation", { name: "Components" });
    for (const set of exampleSets()) {
      expect(within(index).getByRole("link", { name: set.component }).getAttribute("href")).toBe(`#${anchor(set)}`);
    }
  });

  it.each(["light", "dark"])("opens a confirmation in the %s example's theme", async (theme) => {
    const { user } = renderGallery();
    const frame = document.querySelector<HTMLElement>(`[data-example="ConfirmDialog / Delete / ${theme}"]`)!;
    const trigger = within(frame).getByRole("button", { name: "Delete project" });
    trigger.focus();
    await user.keyboard("{Enter}");
    const dialog = await screen.findByRole("alertdialog", { name: "Delete Acme launch?" });
    expect(dialog.closest<HTMLElement>("[data-ps-theme]")?.dataset.psTheme).toBe(theme);
    await user.keyboard("{Escape}");
    await waitFor(() => expect(document.activeElement).toBe(trigger));
  });
});
