// @module-tag unit
/** The workspace's addresses: each matches its route in screens.ts and keeps an odd id inside one path segment. */
import { describe, expect, it } from "vitest";
import { orgHref, projectHref, projectSectionHref } from "./links";

describe("workspace links", () => {
  it("builds the address of an organisation's projects and of a project", () => {
    expect(orgHref("org_1"), "the projects route is /o/:org").toBe("/o/org_1");
    expect(projectHref("proj_1"), "the overview route is /p/:project").toBe("/p/proj_1");
  });

  it("builds the address of a project's personas and Scoring under the project's own", () => {
    expect(projectSectionHref("proj_1", "personas"), "the personas sit under the project").toBe("/p/proj_1/personas");
    expect(projectSectionHref("proj_1", "scorecards"), "and so does Scoring").toBe("/p/proj_1/scorecards");
  });

  it("encodes the id, so one containing a slash cannot point at another route", () => {
    expect(orgHref("a/b"), "the slash is escaped").toBe("/o/a%2Fb");
    expect(projectHref("a?b"), "the question mark is escaped").toBe("/p/a%3Fb");
    expect(projectSectionHref("a/b", "scorecards"), "in a section's address too").toBe("/p/a%2Fb/scorecards");
  });
});
