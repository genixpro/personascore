/**
 * The addresses of the personas module's screens, built in one place so a link, the sidebar and a test all agree
 * with the routes in screens.ts.
 */

/** A project's personas. The id is encoded, so an odd id cannot change which route is matched. */
export function personasHref(projectId: string): string {
  return `/p/${encodeURIComponent(projectId)}/personas`;
}

/** The persona creation wizard, at one of its steps (NewPersonaWizard.tsx), or at its start. */
export function newPersonaHref(projectId: string, step?: string, copyDraft = false): string {
  return `${personasHref(projectId)}/new${step ? `/${encodeURIComponent(step)}` : ""}${copyDraft ? "?copy" : ""}`;
}

/** One persona: who they are, and what research found about people in their role. */
export function personaHref(projectId: string, personaId: string): string {
  return `${personasHref(projectId)}/${encodeURIComponent(personaId)}`;
}

/** A directory listing or unlisted link can carry the project the visitor started in. */
export function directoryHref(key: string, project?: string | null) {
  return `/directory/${encodeURIComponent(key)}${project ? "?project=" + encodeURIComponent(project) : ""}`;
}

/**
 * The directory's review queue. It is not under a project, so the project the reviewer came from rides along in
 * the address, for the header's trail back to that project's Personas screen.
 */
export function directoryReviewHref(project?: string | null) {
  return `/directory/review${project ? "?project=" + encodeURIComponent(project) : ""}`;
}

/** Private sharing controls live under the source persona. */
export function sharingHref(project: string, persona: string) {
  return `${personaHref(project, persona)}/share`;
}

/** A saved committee of the project's personas, where it is edited. */
export function committeeHref(projectId: string, committeeId: string): string {
  return `${personasHref(projectId)}/committees/${encodeURIComponent(committeeId)}`;
}

/**
 * The form for a new committee. `returnTo` is the app address to go back to once it is saved, with the new
 * committee's id added as `committee=`, so a flow that asked for a committee gets it chosen (the scorecard wizard).
 */
export function newCommitteeHref(projectId: string, returnTo?: string): string {
  return `${personasHref(projectId)}/committees/new${returnTo ? `?return=${encodeURIComponent(returnTo)}` : ""}`;
}

/**
 * Where a saved committee leads: back to `returnTo` with the committee chosen, if it is an address in this app's
 * project pages, else to the personas. Anything else is ignored, so a crafted link cannot send someone off the app.
 */
export function afterCommitteeSaved(projectId: string, committeeId: string, returnTo: string | null): string {
  if (!returnTo?.startsWith(`/p/${encodeURIComponent(projectId)}/`)) return personasHref(projectId);
  const join = returnTo.includes("?") ? "&" : "?";
  return `${returnTo}${join}committee=${encodeURIComponent(committeeId)}`;
}
