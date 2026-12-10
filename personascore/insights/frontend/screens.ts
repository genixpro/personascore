/**
 * The insights module's screens. It sits above every project module (pyproject.toml's layers), so it is where a
 * screen that summarizes them all belongs: the project's overview, which draws on personas, scorecards, loops
 * and optimizations (docs/design/project-overview.md).
 */
import { lazyScreen } from "@/general/frontend/navigation/lazyScreen";
import type { ScreenEntry } from "@/general/frontend/navigation/types";

export const insightsScreens: readonly ScreenEntry[] = [
  // Where a project opens: what needs the founder next, and the latest scores.
  {
    id: "project-overview",
    path: "/p/:project",
    component: lazyScreen(() => import("./ProjectOverviewScreen"), "ProjectOverviewScreen"),
  },
];
