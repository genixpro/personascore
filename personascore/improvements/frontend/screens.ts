/**
 * Improve's screens (docs/design/improve.md): every improvement in the project, the wizard that starts one of
 * either kind, and one improvement's versions and decision. links.ts builds the addresses.
 *
 * Improve used to have two sections, "Loops" at `/improve?loop=` and "Optimize content" at `/improve/optimize`.
 * Their addresses still open: the old optimize ones redirect here (OldAddress.tsx), and `?loop=` is redirected by
 * the list itself.
 */
import { lazyScreen } from "@/general/frontend/navigation/lazyScreen";
import type { ScreenEntry } from "@/general/frontend/navigation/types";

// Each screen loads on first visit, in a chunk of its own (navigation/lazyScreen.tsx).
export const improvementsScreens: readonly ScreenEntry[] = [
  {
    id: "improve",
    path: "/p/:project/improve",
    component: lazyScreen(() => import("./ImproveScreen"), "ImproveScreen"),
  },
  // The wizard, one route per step. "new" is a fixed segment, so it is matched before `:improvement` below.
  {
    id: "improve-new",
    path: "/p/:project/improve/new/:step?",
    component: lazyScreen(() => import("./ImprovementWizard"), "ImprovementWizard"),
  },
  {
    id: "improvement",
    path: "/p/:project/improve/:improvement",
    component: lazyScreen(() => import("./ImprovementScreen"), "ImprovementScreen"),
  },
  // Addresses from before Improve was one list; each opens its place in the new one.
  {
    id: "improve-optimize",
    path: "/p/:project/improve/optimize/:rest?/:step?",
    component: lazyScreen(() => import("./OldAddress"), "OldAddress"),
  },
];
