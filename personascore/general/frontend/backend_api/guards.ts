/**
 * Runtime checks on API data. TypeScript types are erased at run time, so the places where a wrong shape would
 * mislead the reader are checked here. For now that is the text of an error response.
 */

/** A plain JSON object (not null, not an array). */
function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

/**
 * The plain-language message from an error response.
 * The contract is { detail: string }. Request-validation errors from the framework arrive as
 * a list of { loc, msg } objects, so those are joined into one sentence rather than dropped.
 */
export function errorDetail(body: unknown, fallback: string): string {
  // A bare JSON string body is taken as the message itself.
  if (typeof body === "string" && body.trim()) return body.trim();
  if (!isRecord(body)) return fallback;
  const d = body.detail;
  if (typeof d === "string" && d.trim()) return d;
  if (Array.isArray(d)) {
    const parts = d
      .map((item) => {
        if (typeof item === "string") return item;
        if (isRecord(item) && typeof item.msg === "string") {
          // FastAPI's `loc` starts with where the value was ("body", "query", "path"); that part means nothing to
          // a reader, so only the field path is kept: "name: Field required".
          const loc = Array.isArray(item.loc)
            ? item.loc.filter((p) => p !== "body" && p !== "query" && p !== "path").join(".")
            : "";
          return loc ? `${loc}: ${item.msg}` : item.msg;
        }
        return "";
      })
      .filter(Boolean);
    if (parts.length) return parts.join("; ");
  }
  return fallback;
}
