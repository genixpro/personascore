/**
 * The addresses of the optimizer's screens, built in one place so a link, a redirect and a test all agree with the
 * routes in screens.ts. They sit under Improve, whose own address the scorecards module keeps.
 */
import { optimizeHref } from "@/scorecards/frontend/links";

export { optimizeHref };

/** One step of the wizard that starts an optimization. */
export function optimizeWizardHref(project: string, step = "format"): string {
  return `${optimizeHref(project)}/new/${encodeURIComponent(step)}`;
}

/** One optimization: its progress while it works, then the best candidate and what the scorecards said. */
export function optimizationHref(project: string, optimization: string): string {
  return `${optimizeHref(project)}/${encodeURIComponent(optimization)}`;
}
