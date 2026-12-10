/**
 * The addresses of the workspace's screens, built in one place so a link, a redirect and a test all agree with
 * the routes in screens.ts.
 */

/** An organisation's projects. The id is encoded, so an odd id cannot change which route is matched. */
export function orgHref(orgId: string): string {
  return `/o/${encodeURIComponent(orgId)}`;
}

/** One project's overview. */
export function projectHref(projectId: string): string {
  return `/p/${encodeURIComponent(projectId)}`;
}

/**
 * The parts of a project that other modules show, by the last segment of their address. The workspace sits beside
 * those modules and may not import them (the layer rule), so it cannot use their own `links.ts`; the names here
 * are kept equal to their routes by a test in the wiring (general/frontend/ProjectNav_test.tsx).
 */
export type ProjectSection = "personas" | "scorecards";

/** The address of one of a project's sections: its personas, or Scoring (its scorecards). */
export function projectSectionHref(projectId: string, section: ProjectSection): string {
  return `${projectHref(projectId)}/${section}`;
}
