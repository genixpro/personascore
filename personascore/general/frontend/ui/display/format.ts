/** Display helpers: counts, dates, sizes and words for values the server sends as identifiers. */

/** "evidence_strength" -> "Evidence strength". Used for any enum-like value without a set label. */
export function humanize(value: string): string {
  const s = value.replaceAll(/[_-]+/g, " ").trim();
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : "";
}

/**
 * The first letter of a name's first two words, to hold a picture's place until it is drawn: "Purchasing agent" is
 * "PA", "Pricing" is "P". A word that starts with a digit or a mark keeps it ("2026 plan" is "2P").
 */
export function initialsOf(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => word[0]?.toUpperCase())
    .join("");
}

/**
 * "1 file", "3 files". Numbers are grouped with en-US (comma thousands) and dates use en-GB, both set explicitly
 * here rather than taken from the browser's locale.
 */
export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;
}

/** A count with thousands separators, "12,345". */
export function count(n: number): string {
  return n.toLocaleString("en-US");
}

/** An ISO date or date-time from the API as a Date, or null when missing or unreadable. */
function parse(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  // A bare date is a calendar day, not midnight UTC: keep it on that day in every time zone.
  const d = /^\d{4}-\d{2}-\d{2}$/.test(iso) ? new Date(`${iso}T12:00:00`) : new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d; // an Invalid Date is not thrown, only NaN inside
}

/** "5 Mar 2026"; empty for no date. The month is a word, so the day/month order can't be misread. */
export function formatDate(iso: string | null | undefined): string {
  const d = parse(iso);
  if (!d) return "";
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

/** "5 Mar 2026, 14:05" in the reader's time zone (24-hour clock). */
export function formatDateTime(iso: string | null | undefined): string {
  const d = parse(iso);
  if (!d) return "";
  return `${formatDate(iso)}, ${d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`;
}

/** A file size in binary units (1 KB = 1024 B): whole KB below 1 MB, one decimal for MB. */
export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

/** A person's monogram: the first letter or digit of their name or email, upper-cased; "?" when there is none. */
export function initial(name: string): string {
  const match = /[\p{L}\p{N}]/u.exec(name);
  return match ? match[0].toUpperCase() : "?";
}
