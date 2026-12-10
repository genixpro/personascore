/** Sample API data for the workspace's tests: a user, their organisations and projects. Helpers only, no tests. */
import type { MeOut, OrgOut, ProjectOut } from "@/general/frontend/backend_api/types";

/** An organisation; by default the personal one every user starts with. */
export function org(overrides: Partial<OrgOut> = {}): OrgOut {
  return { id: "org_1", name: "Ada's workspace", role: "owner", personal: true, manage_api_keys: false, ...overrides };
}

/** The signed-in user, a member of `orgs` (one personal organisation by default). */
export function me(orgs: OrgOut[] = [org()]): MeOut {
  return { uid: "u1", email: "ada@example.com", name: "Ada", orgs };
}

/** A project in `org_1` with a website and a brief; override what the test is about. */
export function project(overrides: Partial<ProjectOut> = {}): ProjectOut {
  return {
    id: "proj_1",
    org_id: "org_1",
    name: "Acme Analytics",
    product: { url: "https://acme.example", brief: "Dashboards for small shops.", category: "", alternatives: [] },
    created_by: "u1",
    created_at: "2026-03-05T10:00:00Z",
    ...overrides,
  };
}
