/** Sample API data for the workspace's tests: a user, their workspaces and projects. Helpers only, no tests. */
import type { MeOut, WorkspaceOut, ProjectOut } from "@/general/frontend/backend_api/types";

/** A workspace; by default the personal one every user starts with. */
export function workspace(overrides: Partial<WorkspaceOut> = {}): WorkspaceOut {
  return {
    id: "workspace_1",
    name: "Ada's workspace",
    role: "owner",
    personal: true,
    manage_api_keys: false,
    ...overrides,
  };
}

/** The signed-in user, a member of `workspaces` (one personal workspace by default). */
export function me(workspaces: WorkspaceOut[] = [workspace()]): MeOut {
  return { user_id: "u1", email: "ada@example.com", name: "Ada", workspaces };
}

/** A project in `workspace_1` with a website and a brief; override what the test is about. */
export function project(overrides: Partial<ProjectOut> = {}): ProjectOut {
  return {
    id: "proj_1",
    workspace_id: "workspace_1",
    name: "Acme Analytics",
    product: {
      url: "https://acme.example",
      description: "Dashboards for small shops.",
      category: "",
      alternatives: [],
    },
    created_by: "u1",
    created_at: "2026-03-05T10:00:00Z",
    ...overrides,
  };
}
