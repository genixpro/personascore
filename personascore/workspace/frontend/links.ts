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
