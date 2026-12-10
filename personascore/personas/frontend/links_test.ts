// @module-tag unit
/** The personas module's addresses: each matches its route in screens.ts and keeps an odd id inside one path segment. */
import { describe, expect, it } from "vitest";
import { committeeHref, directoryHref, newPersonaHref, sharingHref, personaHref, personasHref } from "./links";
import { personasScreens } from "./screens";

describe("personas links", () => {
  it("builds the addresses of a project's personas and of one persona, which are the routes the screens are registered at", () => {
    expect(personasHref("proj_1"), "the personas route is /p/:project/personas").toBe("/p/proj_1/personas");
    expect(personaHref("proj_1", "pers_1"), "a persona sits under its project's personas").toBe(
      "/p/proj_1/personas/pers_1",
    );
    expect(
      personasScreens.map((s) =>
        s.path
          .replace(":project", "proj_1")
          .replace(":persona", "pers_1")
          .replace(":key", "listing_one")
          .replace(":committee", "com_1")
          .replace("/:step?", ""),
      ),
      "the registered routes, with the ids filled in, are those addresses",
    ).toEqual([
      "/directory",
      directoryHref("listing_one"),
      "/directory/review",
      sharingHref("proj_1", "pers_1"),
      personasHref("proj_1"),
      newPersonaHref("proj_1"),
      committeeHref("proj_1", "com_1"),
      personaHref("proj_1", "pers_1"),
    ]);
  });

  it("encodes the ids, so one containing a slash cannot point at another route", () => {
    expect(personasHref("a/b"), "the project's slash is escaped").toBe("/p/a%2Fb/personas");
    expect(personaHref("proj_1", "a?b"), "the persona's question mark is escaped").toBe("/p/proj_1/personas/a%3Fb");
  });
});
