/**
 * The optimizer's screens, all under Improve's "Optimize content" section: the project's optimizations, the wizard
 * that starts one, and one optimization's progress and result. links.ts builds the addresses.
 */
import { lazyScreen } from "@/general/frontend/navigation/lazyScreen";
import type { ScreenEntry } from "@/general/frontend/navigation/types";

// Each screen loads on first visit, in a chunk of its own (navigation/lazyScreen.tsx).
export const optimizerScreens: readonly ScreenEntry[] = [
  {
    id: "optimize",
    path: "/p/:project/improve/optimize",
    component: lazyScreen(() => import("./OptimizeScreen"), "OptimizeScreen"),
  },
  // The wizard, one route per step. "new" is a fixed segment, so it is matched before `:optimization` below.
  {
    id: "optimize-new",
    path: "/p/:project/improve/optimize/new/:step?",
    component: lazyScreen(() => import("./OptimizeWizard"), "OptimizeWizard"),
  },
  {
    id: "optimization",
    path: "/p/:project/improve/optimize/:optimization",
    component: lazyScreen(() => import("./OptimizationScreen"), "OptimizationScreen"),
  },
];
