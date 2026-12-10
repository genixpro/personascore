// @module-tag unit
/** Short permission names for lists of keys and agent connections, where the full sentences do not fit a row. */
import { describe, expect, it } from "vitest";
import { grantSummary } from "./grants";

describe("grantSummary", () => {
  it("names each permission in words, in the order the list gives them", () => {
    expect(grantSummary(["read", "write", "run"])).toBe("Read, change, run jobs");
  });

  it("names the workspace-wide permissions an agent may hold", () => {
    expect(grantSummary(["create_projects", "team", "billing", "credentials"])).toBe(
      "Create projects, team, billing, credentials",
    );
  });

  it("says when nothing is granted rather than showing an empty line", () => {
    expect(grantSummary([])).toBe("No permissions");
  });
});
