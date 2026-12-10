/** The personas module's screens: the people a project's product is for, and one of them with their research. */
import { lazyScreen } from "@/general/frontend/navigation/lazyScreen";
import type { ScreenEntry } from "@/general/frontend/navigation/types";

import { PersonaLoading } from "./PersonaLoading";

// Each screen loads on first visit, in a chunk of its own (navigation/lazyScreen.tsx).
const PersonasScreen = lazyScreen(() => import("./PersonasScreen"), "PersonasScreen");
const PersonaDetailScreen = lazyScreen(() => import("./PersonaDetailScreen"), "PersonaDetailScreen");
const NewPersonaWizard = lazyScreen(() => import("./NewPersonaWizard"), "NewPersonaWizard");
const CommitteeScreen = lazyScreen(() => import("./Committees"), "CommitteeScreen");

// Directory URLs are shared across workspaces. The management screens remain under the source project.
export const personasScreens: readonly ScreenEntry[] = [
  // Shared personas are listed on each project's Personas screen; the old list's address redirects.
  {
    id: "directory",
    path: "/directory",
    component: lazyScreen(() => import("./DirectoryScreen"), "DirectoryRedirect"),
  },
  {
    id: "directory-entry",
    path: "/directory/:key",
    component: lazyScreen(() => import("./DirectoryScreen"), "DirectoryDetailScreen"),
  },
  {
    id: "directory-review",
    path: "/directory/review",
    component: lazyScreen(() => import("./DirectoryReviewScreen"), "DirectoryReviewScreen"),
  },
  {
    id: "persona-sharing",
    path: "/p/:project/personas/:persona/share",
    component: lazyScreen(() => import("./SharingScreen"), "SharingScreen"),
  },
  // The list: who the product is for, adding and removing a persona, and where each one's research stands.
  { id: "personas", path: "/p/:project/personas", component: PersonasScreen },
  // The creation wizard, one route per step. "new" is a fixed segment, so it is matched before `:persona` below.
  { id: "persona-new", path: "/p/:project/personas/new/:step?", component: NewPersonaWizard },
  // A saved committee's editor, or a new one's form: two segments under personas, so never taken for a persona.
  { id: "committee", path: "/p/:project/personas/committees/:committee", component: CommitteeScreen },
  // One persona: who they are, the research into their role with its sources, and the button that starts it.
  { id: "persona", path: "/p/:project/personas/:persona", component: PersonaDetailScreen, pending: PersonaLoading },
];
