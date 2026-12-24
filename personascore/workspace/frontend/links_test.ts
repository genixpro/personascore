// @module-tag unit
/** The workspace's addresses: each matches its route in screens.ts and keeps an odd id inside one path segment. */
import { describe, expect, it } from "vitest";
import { judgeHref, judgesHref, projectHref, workspaceHref } from "./links";

describe("workspace links", () => {
  it("builds the address of a workspace's projects and of a project", () => {
    expect(workspaceHref("workspace_1"), "the projects route is /w/:workspace").toBe("/w/workspace_1");
    expect(projectHref("proj_1"), "the overview route is /p/:project").toBe("/p/proj_1");
  });

  it("builds the address of the Judges and of one step of a Judge's editor", () => {
    expect(judgesHref("workspace_1")).toBe("/w/workspace_1/judges");
    expect(judgeHref("workspace_1", "new", "models")).toBe("/w/workspace_1/judges/new/models");
    expect(judgeHref("workspace_1", "a/b", "name")).toBe("/w/workspace_1/judges/a%2Fb/name");
  });

  it("encodes the id, so one containing a slash cannot point at another route", () => {
    expect(workspaceHref("a/b"), "the slash is escaped").toBe("/w/a%2Fb");
    expect(projectHref("a?b"), "the question mark is escaped").toBe("/p/a%3Fb");
  });
});
