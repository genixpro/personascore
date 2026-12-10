/**
 * The profile's Overview tab: the role summary with its sources, a card for each section the research was asked
 * for (its count and its strongest two findings, linking to the full section), then the facts about the persona.
 * It is the page a founder reads first, so it shows a little of everything and never a claim without a source.
 */
import type { ReactNode } from "react";
import { useSearchParams } from "react-router";
import type { ResearchReportOut } from "@/general/frontend/backend_api/types";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Grid, Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Fact, Facts, Text } from "@/general/frontend/ui/layout/Text";
import { backedClaims, type ClaimSection, claimSections, roleWithMeaning, authoringWeightLabel } from "../format";
import { DemographicSummary } from "./Demographics";
import { Finding, RoleSummary, sourceNumbering } from "./evidence";
import { figureValue } from "./Psychographics";
import { figuresOf, sectionAnchor } from "./ResearchTab";
import type { ProfileSubject } from "./subject";

/** How many findings a card shows before "See all". */
const ON_CARD = 2;

/**
 * The Overview. `facts` are the page's own additions to the persona's facts. Before any research, `empty` (the
 * page's explanation of research) stands in place of the summary and the cards; the facts are shown either way.
 */
export function Overview({
  subject,
  research,
  facts,
  empty,
}: {
  subject: ProfileSubject;
  research: ResearchReportOut | null;
  facts?: ReactNode;
  empty?: ReactNode;
}) {
  return (
    <Stack gap="xl">
      {research ? (
        <>
          <RoleSummary research={research} />
          <Grid min="md" gap="md">
            {claimSections(research).map((section) => (
              <SectionCard key={section.id} section={section} research={research} />
            ))}
          </Grid>
        </>
      ) : (
        empty
      )}

      <Section title="About this persona" level={2}>
        <Panel padding="lg">
          <Facts layout="side" className="persona-facts">
            <Fact label="Part in the purchase">{roleWithMeaning(subject.buying_role)}</Fact>
            {subject.default_committee_weight !== undefined && (
              <Fact label="Default committee weight">{authoringWeightLabel(subject.default_committee_weight)}</Fact>
            )}
            {facts}
          </Facts>
        </Panel>
      </Section>
    </Stack>
  );
}

/**
 * One section as a card: its heading and count, then its strongest findings (first-hand first, `backedClaims`) and
 * a link to the rest on the Research tab. A section that found nothing is its heading and one line.
 */
function SectionCard({ section, research }: { section: ClaimSection; research: ResearchReportOut }) {
  const findings = backedClaims(research, section.kind);
  const demographics = section.id === "demographics" ? research.demographics : null;
  const sourcesOf = sourceNumbering(research);
  // The Research tab at this section, keeping the rest of the address (the directory's destination project).
  const [params] = useSearchParams();
  const target = new URLSearchParams(params);
  target.set("tab", "research");
  return (
    <Panel as="article" padding="md">
      <Section
        title={section.title}
        level={3}
        count={demographics?.length ?? findings.length + figuresOf(section, research)}
      >
        {demographics !== null && demographics !== undefined ? (
          <Stack gap="sm">
            <DemographicSummary research={research} />
            {demographics.length > 0 && (
              <Link href={`?${target.toString()}#${sectionAnchor(section.id)}`} iconEnd="forward">
                See demographics
              </Link>
            )}
          </Stack>
        ) : findings.length === 0 && figuresOf(section, research) > 0 ? (
          <Stack gap="sm">
            {/* No findings, only published figures: the first few as a line each, the rest on the Research tab. */}
            <Stack as="ul" gap="2xs">
              {(research.psychographics ?? []).slice(0, ON_CARD + 1).map(({ data }) => (
                <li key={`${data.dimension}-${data.trait}`}>
                  <Text size="sm">
                    {data.trait} · {figureValue(data)}
                  </Text>
                </li>
              ))}
            </Stack>
            <Link href={`?${target.toString()}#${sectionAnchor(section.id)}`} iconEnd="forward">
              See {section.title.toLowerCase()}
            </Link>
          </Stack>
        ) : findings.length === 0 ? (
          <Text as="p" tone="muted" size="sm">
            Nothing with a source was found.
          </Text>
        ) : (
          <>
            <Stack as="ul" gap="md">
              {findings.slice(0, ON_CARD).map((claim) => (
                <li key={claim.id}>
                  <Finding claim={claim} sources={sourcesOf(claim.source_ids)} />
                </li>
              ))}
            </Stack>
            {/* Only when the card leaves some out. A relative link: it keeps the page, and ResearchTab scrolls to the
                section the hash names. */}
            {findings.length + figuresOf(section, research) > ON_CARD && (
              <Link href={`?${target.toString()}#${sectionAnchor(section.id)}`} iconEnd="forward">
                See all {findings.length + figuresOf(section, research)} {section.title.toLowerCase()}
              </Link>
            )}
          </>
        )}
      </Section>
    </Panel>
  );
}
