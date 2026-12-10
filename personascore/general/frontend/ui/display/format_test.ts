// @module-tag unit
/**
 * The display helpers: numbers and dates read the same for every reader, whatever their browser's locale, and a
 * missing or unreadable value shows as nothing rather than as "Invalid Date".
 */
import { describe, expect, it } from "vitest";
import { count, formatBytes, formatDate, formatDateTime, humanize, initialsOf, plural } from "./format";

describe("format", () => {
  it("turns an identifier into words", () => {
    expect(humanize("evidence_strength"), "underscores become spaces, the first letter a capital").toBe(
      "Evidence strength",
    );
    expect(humanize("cold-visitor"), "hyphens too").toBe("Cold visitor");
    expect(humanize("__"), "nothing but separators is nothing").toBe("");
  });

  it("takes a name's initials from its first two words", () => {
    expect(initialsOf("Purchasing agent"), "two words give two capitals").toBe("PA");
    expect(initialsOf("  pricing   page for buyers "), "extra spaces and later words are ignored").toBe("PP");
    expect(initialsOf("Pricing"), "one word gives one letter").toBe("P");
    expect(initialsOf(""), "no name gives nothing, not a crash").toBe("");
  });

  it("counts things with the right noun and thousands separators", () => {
    expect(plural(1, "project"), "one takes the singular").toBe("1 project");
    expect(plural(0, "project"), "zero takes the plural").toBe("0 projects");
    expect(plural(2, "person", "people"), "an irregular plural is given").toBe("2 people");
    expect(count(12345), "thousands are grouped with a comma").toBe("12,345");
  });

  it("writes a date with the month as a word, keeping a bare date on its calendar day", () => {
    expect(formatDate("2026-03-05"), "a bare date stays on that day in every time zone").toBe("5 Mar 2026");
    expect(formatDate(null), "no date is an empty string").toBe("");
    expect(formatDate("not a date"), "an unreadable date is an empty string").toBe("");
    expect(formatDateTime("2026-03-05T14:05:00"), "a local date-time shows its 24-hour time").toBe("5 Mar 2026, 14:05");
  });

  it("writes file sizes in binary units", () => {
    expect(formatBytes(512), "bytes below 1 KB").toBe("512 B");
    expect(formatBytes(2048), "whole kilobytes below 1 MB").toBe("2 KB");
    expect(formatBytes(5 * 1024 * 1024), "megabytes with one decimal").toBe("5.0 MB");
  });
});
