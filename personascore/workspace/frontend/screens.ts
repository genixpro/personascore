/** The workspace module's screens: the way in, an organisation's projects, and one project's overview. */
import { lazyScreen } from "@/general/frontend/navigation/lazyScreen";
import type { ScreenEntry } from "@/general/frontend/navigation/types";

// Each screen loads on first visit, in a chunk of its own (navigation/lazyScreen.tsx).
const HomeRedirect = lazyScreen(() => import("./HomeRedirect"), "HomeRedirect");
const ProjectsScreen = lazyScreen(() => import("./ProjectsScreen"), "ProjectsScreen");
const ProjectOverviewScreen = lazyScreen(() => import("./ProjectOverviewScreen"), "ProjectOverviewScreen");

export const workspaceScreens: readonly ScreenEntry[] = [
  // The app's root has no page of its own: it sends the user to their first organisation's projects.
  { id: "home", path: "/", component: HomeRedirect },
  // Short paths on purpose (`/o/`, `/p/`): ids are long, and these addresses are shared in chat and email.
  { id: "projects", path: "/o/:org", component: ProjectsScreen },
  {
    id: "api-keys",
    path: "/o/:org/settings/api-keys",
    component: lazyScreen(() => import("./ApiKeysScreen"), "ApiKeysScreen"),
  },
  {
    id: "agent-connections",
    path: "/o/:org/settings/agent-connections",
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
  { id: "team", path: "/o/:org/settings/members", component: lazyScreen(() => import("./TeamScreen"), "TeamScreen") },
  {
    id: "team-invitation",
    path: "/invite/:token",
    component: lazyScreen(() => import("./InvitationScreen"), "InvitationScreen"),
  },
  { id: "judges", path: "/o/:org/judges", component: lazyScreen(() => import("./JudgesScreen"), "JudgesScreen") },
  { id: "billing", path: "/o/:org/billing", component: lazyScreen(() => import("./BillingScreen"), "BillingScreen") },
  // Where a project opens: what it is about and what to do next.
  { id: "project-overview", path: "/p/:project", component: ProjectOverviewScreen },
];
