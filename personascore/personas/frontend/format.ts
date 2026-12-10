/**
 * How the personas screens word a buying role, a weight, where a persona's research stands and how a researched
 * claim is backed. Kept apart from the screens so the list and a persona's own page say the same thing the same
 * way, and so the rules can be tested without rendering.
 */
import type {
  Backing,
  BuyingRole,
  ClaimKind,
  DirectoryEntry,
  ClaimOut,
  PersonaOut,
  ResearchReportOut,
  ResearchModule,
  SourceOut,
} from "@/general/frontend/backend_api/types";
import type { StatusTone } from "@/general/frontend/ui/display/Chips";
import { formatDate, formatDateTime, humanize, plural } from "@/general/frontend/ui/display/format";
import { isActive } from "@/general/frontend/ui/display/JobProgress";

/**
 * Who published a shared persona and when it was researched, on one line. The publisher's type ("Persona Score" or
 * "Community") is shown apart from the display name a community publisher chose, so a name cannot pose as editorial.
 */
export function publisherLine(entry: Pick<DirectoryEntry, "origin" | "publisher" | "researched_at">): string {
  return [
    entry.origin === "editorial" ? "Persona Score" : `Community · ${entry.publisher}`,
    entry.researched_at && `Researched ${entry.researched_at.slice(0, 10)}`,
  ]
    .filter(Boolean)
    .join(" · ");
}

/**
 * The part a persona plays when the product is bought: the word shown for it, and what it means in one line. The
 * keys are the API's `BuyingRole` values, in the order the form offers them.
 */
export const ROLES: Record<BuyingRole, { label: string; meaning: string }> = {
  budget_owner: { label: "Budget owner", meaning: "signs off the spend" },
  evaluator: { label: "Evaluator", meaning: "compares the options and recommends one" },
  user: { label: "User", meaning: "works with the product day to day" },
  gatekeeper: { label: "Gatekeeper", meaning: "can block the purchase, such as security or legal" },
  influencer: { label: "Influencer", meaning: "is listened to but does not decide" },
};

/** What each weight means when drafting from a committee, indexed by the weight itself (0 to 4, as the API allows). */
export const AUTHORING_WEIGHTS: readonly string[] = [
  "0 · no priority",
  "1 · low priority",
  "2 · standard priority",
  "3 · high priority",
  "4 · highest priority",
];

/** The word for a buying role; a role from a newer server that this build does not know is shown in plain words. */
export function roleLabel(role: BuyingRole): string {
  // The lookup is typed as always present, but the value comes from the server, which may be newer than this build.
  const known = ROLES[role] as { label: string } | undefined;
  return known?.label ?? humanize(role);
}

/** A buying role with its one-line meaning, "Evaluator · compares the options and recommends one". */
export function roleWithMeaning(role: BuyingRole): string {
  // As in roleLabel: a role this build does not know has no meaning to add, only its name in plain words.
  const known = ROLES[role] as { label: string; meaning: string } | undefined;
  return known ? `${known.label} · ${known.meaning}` : humanize(role);
}

/** A weight with what it means when drafting from a committee; one outside 0 to 4 (a newer server's) is the bare number. */
export function authoringWeightLabel(weight: number): string {
  return AUTHORING_WEIGHTS[weight] ?? String(weight);
}

/**
 * Where a persona's research stands, as the words and the kit's status tone to show. The newest run decides
 * first: while it is queued or working the persona is being researched, and if it failed that is said even when
 * an older run's findings are still there (the persona's own page shows both). Otherwise the date of the research
 * it has, or that it has none.
 */
export function researchStatus(persona: Pick<PersonaOut, "researched_at" | "research_job">): {
  label: string;
  tone: StatusTone;
} {
  const job = persona.research_job;
  if (job && isActive(job.state)) return { label: "Researching…", tone: "open" };
  if (job?.state === "failed") return { label: "Research failed", tone: "not-hold" };
  if (persona.researched_at) return { label: `Researched ${formatDate(persona.researched_at)}`, tone: "holds" };
  return { label: "Not researched", tone: "neutral" };
}

/**
 * Every section a persona's research can cover, in the order the screens show them: its heading, the word for one
 * of its claims, what it means for a reader who does not know the term, and the kind of claim it holds. The role
 * holds no claims: it is the research's role summary. The ids are the API's `ResearchModule` values and the kinds
 * its `ClaimKind` values (the backend's map is `KIND_OF_SECTION` in ontology/backend/sections.py).
 *
 * This is the registry the persona page is built from. A new section is one more entry here; a section whose
 * content is not a list of claims would also add its own components to the profile (docs/design/persona-page.md).
 */
export const RESEARCH_SECTIONS: readonly SectionWording[] = [
  { id: "role", title: "Role", one: "Role", meaning: "What they are responsible for.", kind: null },
  { id: "pains", title: "Pains", one: "Pain", meaning: "What gets in their way.", kind: "pain" },
  {
    id: "triggers",
    title: "Triggers",
    one: "Trigger",
    meaning: "What makes them start looking for a product.",
    kind: "trigger",
  },
  { id: "objections", title: "Objections", one: "Objection", meaning: "Why they might say no.", kind: "objection" },
  {
    id: "demographics",
    title: "Demographics",
    one: "Demographic",
    meaning: "Facts published about people in this role.",
    kind: "demographic",
  },
  {
    id: "psychographics",
    title: "Psychographics",
    one: "Psychographic",
    meaning: "How they tend to think, what they value and how they decide.",
    kind: "psychographic",
  },
  {
    id: "tools",
    title: "Tools & workflow",
    one: "Tool or workflow",
    meaning: "The tools they use and how their week runs.",
    kind: "tool",
  },
  {
    id: "buying",
    title: "Buying behaviour",
    one: "Buying step",
    meaning: "How they evaluate and buy.",
    kind: "buying_step",
  },
];

/** How one research section is worded, and the kind of claim it holds (none for the role). */
export interface SectionWording {
  id: ResearchModule;
  title: string;
  one: string;
  meaning: string;
  kind: ClaimKind | null;
}

/** A section that holds claims: every one but the role. */
export type ClaimSection = SectionWording & { kind: ClaimKind };

/** A claim the API says has a source behind it. */
export type BackedClaim = ClaimOut & { backing: "first_hand" | "cited" };

/**
 * The claim sections a research run was asked for, in the registry's order. A section that was not asked for was
 * not researched, so it is never shown, not even as empty. One this build does not know (a newer server's) is left
 * out, since there is nothing here to word it with.
 */
export function claimSections(research: Pick<ResearchReportOut, "researched_modules">): ClaimSection[] {
  return RESEARCH_SECTIONS.filter(
    (section): section is ClaimSection => section.kind !== null && research.researched_modules.includes(section.id),
  );
}

/**
 * A section's claims that have a source, first-hand ones first and otherwise in the research's order: people in
 * the role speaking for themselves are the stronger evidence, so they lead wherever only a few are shown.
 */
export function backedClaims(research: Pick<ResearchReportOut, "claims">, kind: ClaimKind): BackedClaim[] {
  const backed = research.claims.filter(
    (claim): claim is BackedClaim => claim.kind === kind && isBacked(claim.backing),
  );
  return [...backed.filter((c) => c.backing === "first_hand"), ...backed.filter((c) => c.backing !== "first_hand")];
}

/** The word for one claim of a kind, "Pain"; a kind this build does not know is shown in plain words. */
export function claimKindLabel(kind: ClaimKind): string {
  return RESEARCH_SECTIONS.find((section) => section.kind === kind)?.one ?? humanize(kind);
}

/**
 * Whether a claim has a source behind it. Only the two backings this build knows count: a claim with no source,
 * or with a backing a newer server invented, is never shown among the findings.
 */
export function isBacked(backing: Backing): backing is "first_hand" | "cited" {
  return backing === "first_hand" || backing === "cited";
}

/**
 * How a backed claim is marked: the short label and the status tone. First-hand (people in the role speaking for
 * themselves, on a forum or a review site) is the stronger of the two; the word says which, never the colour alone.
 */
export const BACKING_MARKS: Record<"first_hand" | "cited", { label: string; tone: StatusTone }> = {
  first_hand: { label: "First-hand", tone: "holds" },
  cited: { label: "Other sources", tone: "open" },
};

/**
 * When a research run was written and how much it holds, for the line under the research's heading:
 * "Researched 8 Mar 2026, 14:00 · 3 findings from 3 sources". Only sourced claims and verified demographic and
 * psychographic observations count as findings.
 */
export function researchSummary(
  research: Pick<ResearchReportOut, "created_at" | "claims" | "demographics" | "psychographics" | "sources">,
): string {
  const findings =
    research.claims.filter((claim) => isBacked(claim.backing)).length +
    (research.demographics?.length ?? 0) +
    (research.psychographics?.length ?? 0);
  return `Researched ${formatDateTime(research.created_at)} · ${plural(findings, "finding")} from ${plural(research.sources.length, "source")}`;
}

/** The name a source is shown by: its site, taken from its address when the API gave none, or that it is unknown. */
export function sourceName(source: Pick<SourceOut, "domain" | "url">): string {
  if (source.domain) return source.domain;
  if (source.url) {
    try {
      return new URL(source.url).host.replace(/^www\./, "");
    } catch {
      // Not an absolute address: there is no site to read out of it.
    }
  }
  return "Unknown site";
}

/** A page's address as link text: without the scheme, which says nothing. One that cannot be parsed is shown as it is. */
export function sourceAddress(url: string): string {
  try {
    const { host, pathname, search } = new URL(url);
    return `${host}${pathname === "/" ? "" : pathname}${search}`;
  } catch {
    return url;
  }
}
