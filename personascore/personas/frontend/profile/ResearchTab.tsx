/**
 * The profile's Research tab: every section the research was asked for on one scrolling page, beside a sticky
 * outline of them with their counts. Each finding names its backing and its sources; a section's guesses (claims
 * with no source) stay in a closed disclosure at its foot, apart from the findings, as everywhere.
 */
import { useEffect } from "react";
import { useLocation } from "react-router";
import type { ResearchReportOut, ResearchModule } from "@/general/frontend/backend_api/types";
import { Disclosure } from "@/general/frontend/ui/collections/Disclosure";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Text } from "@/general/frontend/ui/layout/Text";
import { PageOutline } from "@/general/frontend/ui/screen/PageOutline";
import { backedClaims, type ClaimSection, claimSections, isBacked } from "../format";
import { Demographics } from "./Demographics";
import { Finding, sourceNumbering } from "./evidence";
import { Psychographics } from "./Psychographics";

/** The id of a section's element on the Research tab, which the outline and the Overview's links point at. */
export function sectionAnchor(section: ResearchModule): string {
  return `research-${section}`;
}

/** The Research tab. */
export function ResearchTab({ research }: { research: ResearchReportOut }) {
  const sections = claimSections(research);
  const { hash } = useLocation();
  // Arriving from an Overview card's "See all": bring its section into view once the tab has drawn it.
  useEffect(() => {
    if (!hash) return;
    document.querySelector(`[id="${decodeURIComponent(hash.slice(1))}"]`)?.scrollIntoView?.({ block: "start" });
  }, [hash]);

  return (
    <div className="persona-research">
      <Stack gap="md" className="persona-research-side">
        <PageOutline
          label="Research"
          items={sections.map((section) => ({
            id: sectionAnchor(section.id),
            label: section.title,
            count:
              section.id === "demographics" && research.demographics !== null && research.demographics !== undefined
                ? research.demographics.length
                : backedClaims(research, section.kind).length + figuresOf(section, research),
          }))}
        />
        {/* The key to the marks, once, beside the findings rather than in the way of the first one. */}
        {(!research.demographics || research.claims.some((claim) => isBacked(claim.backing))) && (
          <Panel padding="md" className="persona-research-key">
            <MarksKey />
          </Panel>
        )}
      </Stack>
      <Stack gap="xl">
        {sections.map((section) => (
          <ResearchSectionBody key={section.id} section={section} research={research} />
        ))}
      </Stack>
    </div>
  );
}

/** The key to the two marks a finding carries, said once wherever findings are listed. */
export function MarksKey({ className }: { className?: string }) {
  return (
    <Text as="p" tone="muted" size="sm" className={className}>
      <StatusMark tone="holds">First-hand</StatusMark> people in this role speaking for themselves, such as on a forum
      or a review site. <StatusMark tone="open">Other sources</StatusMark> pages written about them. A confidence
      diamond shows how strongly the model thinks the evidence supports a finding.
    </Text>
  );
}

/**
 * One section in full: its heading, count and meaning, its findings as cards, then its guesses kept apart. On the
 * Research tab it carries the anchor the outline and the Overview point at; in a preview, where several personas
 * can share a screen, it carries none, so no two elements share an id.
 */
export function ResearchSectionBody({
  section,
  research,
  level = 2,
  anchored = true,
}: {
  section: ClaimSection;
  research: ResearchReportOut;
  level?: 2 | 3;
  anchored?: boolean;
}) {
  // Null or absent identifies a legacy prose-only research packet.
  if (section.id === "demographics" && research.demographics !== null && research.demographics !== undefined) {
    return (
      <div id={anchored ? sectionAnchor(section.id) : undefined} className="persona-research-section">
        <Section title={section.title} level={level} count={research.demographics.length} note={section.meaning}>
          <Demographics research={research} level={level} />
        </Section>
      </div>
    );
  }
  const findings = backedClaims(research, section.kind);
  const guesses = research.claims.filter((claim) => claim.kind === section.kind && !isBacked(claim.backing));
  const sourcesOf = sourceNumbering(research);
  const figures = figuresOf(section, research);
  return (
    <div id={anchored ? sectionAnchor(section.id) : undefined} className="persona-research-section">
      <Section title={section.title} level={level} count={findings.length + figures} note={section.meaning}>
        {findings.length === 0 && figures === 0 ? (
          <Text as="p" tone="muted">
            Nothing with a source was found.
          </Text>
        ) : findings.length === 0 ? null : (
          <Stack as="ul" gap="sm" aria-label={`${section.title} found`}>
            {findings.map((claim) => (
              <li key={claim.id}>
                <Panel padding="md">
                  <Finding claim={claim} sources={sourcesOf(claim.source_ids)} />
                </Panel>
              </li>
            ))}
          </Stack>
        )}
        {figures > 0 && <Psychographics research={research} level={level} />}
        {guesses.length > 0 && (
          <Panel padding="md">
            <Disclosure title={`Unsupported guesses (${guesses.length})`}>
              <Stack gap="xs">
                <Text as="p" tone="muted" size="sm">
                  No source was found for these, so they are guesses to check before you rely on them.
                </Text>
                <Stack as="ul" gap="xs">
                  {guesses.map((claim) => (
                    <li key={claim.id}>
                      <Text as="p" tone="muted" size="sm" className="research-prose">
                        {claim.statement}
                      </Text>
                    </li>
                  ))}
                </Stack>
              </Stack>
            </Disclosure>
          </Panel>
        )}
      </Section>
    </div>
  );
}

/** How many published figures a section holds beside its findings: only psychographics has them. */
export function figuresOf(section: ClaimSection, research: Pick<ResearchReportOut, "psychographics">): number {
  return section.id === "psychographics" ? (research.psychographics?.length ?? 0) : 0;
}
