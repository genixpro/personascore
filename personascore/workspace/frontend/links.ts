/**
 * The addresses of the workspace's screens, built in one place so a link, a redirect and a test all agree with
 * the routes in screens.ts.
 */

/** A workspace's projects. The id is encoded, so an odd id cannot change which route is matched. */
export function workspaceHref(workspaceId: string): string {
  return `/w/${encodeURIComponent(workspaceId)}`;
}

/** One project's overview. */
export function projectHref(projectId: string): string {
  return `/p/${encodeURIComponent(projectId)}`;
}
