/**
 * Every screen the app has, gathered from the modules' `screens.ts` files. A module adds a screen by registering
 * it in its own file; this list only joins them, so modules don't collide here. This is wiring: it imports the
 * modules, so nothing but the app root may import it.
 */
import { improvementsScreens } from "@/improvements/frontend/screens";
import { insightsScreens } from "@/insights/frontend/screens";
import { personasScreens } from "@/personas/frontend/screens";
import { scorecardsScreens } from "@/scorecards/frontend/screens";
import { workspaceScreens } from "@/workspace/frontend/screens";
import type { ScreenEntry } from "./types";

/**
 * Joins the modules' registrations into one list, in the order given. Throws for an id or a path registered
 * twice: react-router would silently show only the first of two screens at one address, so the mistake must fail
 * loudly (at import, in every test) rather than one screen quietly vanishing.
 */
export function collectScreens(...modules: readonly (readonly ScreenEntry[])[]): ScreenEntry[] {
  const ids = new Set<string>();
  const paths = new Set<string>();
  const screens = modules.flat();
  for (const screen of screens) {
    if (ids.has(screen.id)) throw new Error(`Screen "${screen.id}" is registered twice.`);
    if (paths.has(screen.path)) throw new Error(`Two screens are registered at "${screen.path}".`);
    ids.add(screen.id);
    paths.add(screen.path);
  }
  return screens;
}

/** The screens the app shows, computed once at module load. A new module's screens are added to this call. */
export const SCREENS: readonly ScreenEntry[] = collectScreens(
  workspaceScreens,
  personasScreens,
  scorecardsScreens,
  improvementsScreens,
  insightsScreens,
);
