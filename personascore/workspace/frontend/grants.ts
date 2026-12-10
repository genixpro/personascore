/**
 * Short names for the permissions an API key or agent connection holds, for one line of a list row. The forms that
 * grant them use full sentences ("Start jobs and spend workspace credits"); a row only needs to tell keys apart.
 */
import type { AgentGrant } from "@/general/frontend/backend_api/types";

const SHORT: Record<AgentGrant, string> = {
  read: "read",
  write: "change",
  run: "run jobs",
  create_projects: "create projects",
  team: "team",
  billing: "billing",
  credentials: "credentials",
};

/** The permissions as one sentence-case phrase: "Read, change, run jobs". */
export function grantSummary(grants: readonly AgentGrant[]): string {
  if (!grants.length) return "No permissions";
  const words = grants.map((grant) => SHORT[grant]).join(", ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
