/**
 * The scorecards module's screens. Scoring opens on the project's scorecards; a card's page scores pages with it and
 * lists its history; a run's page shows its progress, then its result. Improve keeps improvement loops.
 */
import { lazyScreen } from "@/general/frontend/navigation/lazyScreen";
import type { ScreenEntry } from "@/general/frontend/navigation/types";

// Each screen loads on first visit, in a chunk of its own (navigation/lazyScreen.tsx).
const ScoreRunScreen = lazyScreen(() => import("./ScoreRunScreen"), "ScoreRunScreen");

// Both sit under the project's own address (`/p/:project`, the workspace's overview), so the sidebar's project
// links and these addresses share one prefix. links.ts builds the addresses.
export const scorecardsScreens: readonly ScreenEntry[] = [
  {
    id: "scorecards",
    path: "/p/:project/scorecards",
    component: lazyScreen(() => import("./ScorecardsScreen"), "ScorecardsScreen"),
  },
  // The creation wizard, one route per step. "new" is a fixed segment, so it is matched before `:card` below.
  {
    id: "scorecard-new",
    path: "/p/:project/scorecards/new/:step?",
    component: lazyScreen(() => import("./ScorecardWizard"), "ScorecardWizard"),
  },
  {
    id: "scorecard",
    path: "/p/:project/scorecards/:card",
    component: lazyScreen(() => import("./ScorecardScreen"), "ScorecardScreen"),
  },
  {
    id: "improve",
    path: "/p/:project/improve",
    component: lazyScreen(() => import("./ImproveScreen"), "ImproveScreen"),
  },
  // Scoring's old address, from before it opened on the scorecards: it redirects there, keeping its query.
  {
    id: "scores",
    path: "/p/:project/scores",
    component: lazyScreen(() => import("./ScoringRedirect"), "ScoringRedirect"),
  },
  // One run: what it is doing while it works, then the panel's score and each persona's evidence.
  { id: "score-run", path: "/p/:project/scores/:run", component: ScoreRunScreen },
];
