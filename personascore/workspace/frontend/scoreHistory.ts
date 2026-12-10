/**
 * The words for one row of the workspace's score history (billing/activity.py on the server).
 *
 * The server joins each job's reservation and settlement into one row. These functions say, for a founder, what the
 * row was (what ran and on what) and how its cost came about, so the screen never shows ledger terms such as
 * "reservation" or a settlement of zero.
 */
import type { Activity } from "@/general/frontend/backend_api/types";

const DID = { score: "Scored", research: "Researched" } as const;
const UNNAMED = { score: "Page score", research: "Persona research", optimize: "Improvement run" } as const;

/** What happened: "Scored https://acme.example", "Researched Procurement manager", "Starter scores". */
export function activityTitle(row: Activity): string {
  if (row.kind === "grant") return row.starter === false ? "Scores granted" : "Starter scores";
  if (row.kind === "purchase") return "Score pack bought";
  if (!row.action) return "Job";
  // An improvement run has no subject to show, and a deleted persona has no name: say what kind of job it was.
  if (row.action === "optimize" || !row.subject) return UNNAMED[row.action];
  return `${DID[row.action]} ${row.subject}`;
}

/** How a job's cost came about, or null for scores added to the workspace. */
export function activityDetail(row: Activity): string | null {
  if (row.kind !== "job") return null;
  if (!row.settled) return `Running, holding ${-row.scores} scores`;
  if (row.free && row.scores === 0) return "Free research";
  const returned = row.returned ?? 0;
  if (row.scores === 0) return returned ? `Nothing delivered, ${returned} returned` : "No charge";
  return returned ? `Used ${-row.scores}, ${returned} returned unused` : `Used ${-row.scores}`;
}

/** A change in scores with its sign: "+100", "−3" (a true minus sign, as figures are set), "0". */
export function signedScores(n: number): string {
  if (n > 0) return `+${n}`;
  return n < 0 ? `−${-n}` : "0";
}
