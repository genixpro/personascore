/**
 * The workspace module's screens: the way in, a workspace's projects and its settings. A project's overview
 * (`/p/:project`) summarizes the modules above this one, so the insights module registers it.
 */
import { lazyScreen } from "@/general/frontend/navigation/lazyScreen";
import type { ScreenEntry } from "@/general/frontend/navigation/types";

// Each screen loads on first visit, in a chunk of its own (navigation/lazyScreen.tsx).
const HomeRedirect = lazyScreen(() => import("./HomeRedirect"), "HomeRedirect");
const ProjectsScreen = lazyScreen(() => import("./ProjectsScreen"), "ProjectsScreen");

export const workspaceScreens: readonly ScreenEntry[] = [
  // The app's root has no page of its own: it sends the user to their first workspace's projects.
  { id: "home", path: "/", component: HomeRedirect },
  // Short paths on purpose (`/w/`, `/p/`): ids are long, and these addresses are shared in chat and email.
  { id: "projects", path: "/w/:workspace", component: ProjectsScreen },
  {
    id: "api-keys",
    path: "/w/:workspace/settings/api-keys",
    component: lazyScreen(() => import("./ApiKeysScreen"), "ApiKeysScreen"),
  },
  {
    id: "agent-connections",
    path: "/w/:workspace/settings/agent-connections",
    component: lazyScreen(() => import("./AgentConnectionsScreen"), "AgentConnectionsScreen"),
  },
  {
    id: "agent-consent",
    path: "/agent-consent",
    component: lazyScreen(() => import("./AgentConsentScreen"), "AgentConsentScreen"),
  },
  { id: "cli-login", path: "/cli-login", component: lazyScreen(() => import("./CliLoginScreen"), "CliLoginScreen") },
  {
    id: "cli-sessions",
    path: "/account/terminals",
    component: lazyScreen(() => import("./CliLoginScreen"), "CliSessionsScreen"),
  },
  {
    id: "team",
    path: "/w/:workspace/settings/members",
    component: lazyScreen(() => import("./TeamScreen"), "TeamScreen"),
  },
  {
    id: "team-invitation",
    path: "/invite/:token",
    component: lazyScreen(() => import("./InvitationScreen"), "InvitationScreen"),
  },
  { id: "judges", path: "/w/:workspace/judges", component: lazyScreen(() => import("./JudgesScreen"), "JudgesScreen") },
  {
    // One route for every step, so the draft lives while the owner moves between them. `new` builds a Judge.
    id: "judge-editor",
    path: "/w/:workspace/judges/:judge/:step?",
    component: lazyScreen(() => import("./JudgeEditor"), "JudgeEditorScreen"),
  },
  {
    id: "billing",
    path: "/w/:workspace/billing",
    component: lazyScreen(() => import("./BillingScreen"), "BillingScreen"),
  },
];
