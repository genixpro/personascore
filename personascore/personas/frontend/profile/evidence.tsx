/**
 * The evidence pieces every view of a persona's research shares: a finding with its backing and source chips, the
 * chips themselves, a source's row in the list of sources, the numbering that ties a chip to its row, and the role
 * summary. Used by the persona profile's tabs (PersonaProfile.tsx) and the compact preview (ProfilePreview.tsx).
 */
import { ConfidenceMark } from "@/general/frontend/ui/display/Measures";
import type { ResearchConfidence, ResearchReportOut, SourceOut } from "@/general/frontend/backend_api/types";
import { Link } from "@/general/frontend/ui/controls/Link";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Fig, Text } from "@/general/frontend/ui/layout/Text";
import { BACKING_MARKS, type BackedClaim, sourceAddress, sourceName } from "../format";
import "./evidence.css";

/** A source with its number: its place in the research's list of sources, counted from 1. */
export interface NumberedSource {
  source: SourceOut;
  n: number;
}

/**
 * The sources a list of ids names, numbered by their place in the research's list of sources, in the ids' order.
 * Numbering by place lets a chip be matched to its row in the list even when several sources share one site. An
 * id the research does not hold is left out rather than drawn as an empty chip.
 */
export function sourceNumbering(
  research: Pick<ResearchReportOut, "sources">,
): (ids: readonly string[]) => NumberedSource[] {
  const numbered = new Map<string, NumberedSource>(
    research.sources.map((source, index) => [source.id, { source, n: index + 1 }]),
  );
  return (ids) => ids.flatMap((id) => numbered.get(id) ?? []);
}

export function Assessment({ assessment }: { assessment?: ResearchConfidence | null }) {
  if (!assessment) return null;
  return (
    <Inline as="span" gap="xs">
      <Text size="sm">Research confidence</Text>
      <ConfidenceMark size="sm" level={assessment.level} />
      <Text size="sm" tone="muted">
        {assessment.reason}
      </Text>
    </Inline>
  );
}

/** One finding: the claim in a sentence, how it is backed in a word, and a chip for each page it rests on. */
export function Finding({ claim, sources }: { claim: BackedClaim; sources: NumberedSource[] }) {
  const mark = BACKING_MARKS[claim.backing];
  return (
    <Stack gap="xs">
      <Text as="p" className="research-prose">
        {claim.statement}
      </Text>
      <Inline gap="xs">
        <StatusMark tone={mark.tone}>{mark.label}</StatusMark>
        <Assessment assessment={claim.confidence} />
        <SourceChips sources={sources} />
      </Inline>
    </Stack>
  );
}

/**
 * A chip per source: its number in the list of sources and its site. A source with an address is a link that
 * opens in a new tab; one known only by its site is a chip that goes nowhere. Renders nothing for no sources.
 */
export function SourceChips({ sources }: { sources: NumberedSource[] }) {
  if (sources.length === 0) return null;
  return (
    <Inline as="ul" gap="2xs" aria-label="Sources" className="source-chip-list">
      {sources.map(({ source, n }) => (
        // The hover title says which of a site's pages this is: the page's title when the provider gave one,
        // else its address. It sits on the item because the kit's Link takes no title of its own.
        <li key={source.id} title={sourceHint(source)}>
          <SourceChip source={source} n={n} />
        </li>
      ))}
    </Inline>
  );
}

/** What hovering a source's chip says about it; nothing more is known of a source without an address than its site. */
function sourceHint(source: SourceOut): string {
  if (!source.url) return "Only the site is known, not the page";
  return source.title || sourceAddress(source.url);
}

/** One source as a chip. The number is for the eye; a screen reader hears "reddit.com, source 3". */
function SourceChip({ source, n }: NumberedSource) {
  const name = sourceName(source);
  const label = (
    <>
      <span className="fig source-chip-n" aria-hidden="true">
        {n}
      </span>
      {name}
      <span className="visually-hidden">, source {n}</span>
    </>
  );
  if (!source.url) {
    return (
      <span className="source-chip" data-unlinked="">
        {label}
      </span>
    );
  }
  return (
    // noreferrer: the page opened is someone else's, and is not told where its visitor came from. noopener: nor
    // is it handed a way back into this tab.
    <Link href={source.url} target="_blank" rel="noreferrer noopener" className="source-chip">
      {label}
      <span className="visually-hidden">, opens in a new tab</span>
    </Link>
  );
}

/**
 * One source in the list: its number, its site, whether it is first-hand, its title when the provider gave one,
 * and the link to the page. A source known only by its site says so in place of a link.
 */
export function SourceRow({ source, n }: NumberedSource) {
  return (
    <Inline gap="sm" align="baseline" wrap={false}>
      <Fig className="source-row-n" aria-hidden="true">
        {n}
      </Fig>
      <Stack gap="none" className="source-row-text">
        <Inline gap="xs">
          <Text weight="semibold">{sourceName(source)}</Text>
          {/* The sources that make a claim first-hand: a forum or review site, where people speak for themselves. */}
          {source.kind === "practitioner_account" && <StatusMark tone="holds">First-hand</StatusMark>}
        </Inline>
        {source.title && <Text>{source.title}</Text>}
        {source.url ? (
          <Link href={source.url} target="_blank" rel="noreferrer noopener" iconEnd="external">
            {sourceAddress(source.url)}
            <span className="visually-hidden"> (opens in a new tab)</span>
          </Link>
        ) : (
          <Text tone="faint" size="sm">
            Only the site is known, not the page.
          </Text>
        )}
      </Stack>
    </Inline>
  );
}

/**
 * The research's summary of the role, with a chip for each source it rests on, or a line saying it rests on none.
 * Large where it opens the Overview; body size where it opens a preview.
 */
export function RoleSummary({ research, level = 2 }: { research: ResearchReportOut; level?: 2 | 3 }) {
  const roleSources = sourceNumbering(research)(research.role_source_ids);
  return (
    <Section title="Their role" level={level}>
      <Text as="p" size={level === 2 ? "lg" : undefined} className="research-prose">
        {research.role_summary}
      </Text>
      <Assessment assessment={research.role_confidence} />
      <SourceChips sources={roleSources} />
      {/* Said rather than left blank: a summary with no chips under it should not pass for a sourced one. */}
      {roleSources.length === 0 && (
        <Text as="p" tone="faint" size="sm">
          No source was found for this summary.
        </Text>
      )}
    </Section>
  );
}
