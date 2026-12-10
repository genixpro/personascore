/**
 * A persona's profile (docs/design/persona-page.md): a header that names the persona once, then its research in
 * tabs, Overview, Research and Sources, each built from the sections the research was asked for
 * (`RESEARCH_SECTIONS` in format.ts). The project's persona page and the directory's listing page both render it;
 * each passes its own trail, actions, job banner and facts, and the profile owns the layout.
 *
 * Sections scale through the registry: a new claim section appears as an Overview card, a Research section with a
 * place in the outline, and its sources, with no change here. Areas scale through `PROFILE_TABS`.
 */
import type { ReactNode } from "react";
import { useSearchParams } from "react-router";
import { characterLabel } from "@/general/frontend/ui/display/Chips";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader, type ScreenHeaderProps } from "@/general/frontend/ui/screen/ScreenHeader";
import { SectionTabs } from "@/general/frontend/ui/screen/SectionTabs";
import { Overview } from "./Overview";
import { Portrait } from "./Portrait";
import { ResearchTab } from "./ResearchTab";
import { SourcesTab } from "./SourcesTab";
import type { ProfileSubject } from "./subject";
import "./profile.css";

export type { ProfileSubject } from "./subject";

/** The header's trail and actions, which the page passes through to ScreenHeader's slots of the same names. */
interface PersonaProfileProps extends Pick<ScreenHeaderProps, "trail" | "secondary" | "primary"> {
  subject: ProfileSubject;
  /** The kind of page, the line above the name: "Persona", "Shared persona". */
  label: string;
  /** The project named in the browser tab, when there is one. */
  context?: string;
  /** Where the research stands, or who published it: the line under the description. */
  status?: ReactNode;
  /** A job in progress or failed, and any refusal: shown under the header on every tab. */
  banner?: ReactNode;
  /** Facts the page adds to the Overview's, such as the publisher. */
  facts?: ReactNode;
  /** What the Overview shows in place of the research while the persona has none, above the facts. */
  empty: ReactNode;
  /** Areas only this page has, after the research's tabs: the project page's Scorecards. */
  extraTabs?: readonly ProfileExtraTab[];
}

/** An area a page adds to the profile: its tab's id and label, and its content while it is open. */
export interface ProfileExtraTab {
  id: string;
  label: string;
  content: ReactNode;
}

/** The areas of a researched persona, in the order the tabs show them. The first is the default. */
export const PROFILE_TABS = [
  { id: "overview", label: "Overview" },
  { id: "research", label: "Research" },
  { id: "sources", label: "Sources" },
] as const;

/** A stable empty list, so a page with no tabs of its own gives the same value on every render. */
const NO_EXTRA_TABS: readonly ProfileExtraTab[] = [];

/** The tab the address names, or the first when it names none this page has. */
function tabOf(value: string | null, tabs: readonly { id: string }[]): string {
  return tabs.find((tab) => tab.id === value)?.id ?? PROFILE_TABS[0].id;
}

/** The profile: header, banner, then the tabs, or the empty state before any research. */
export function PersonaProfile({
  subject,
  label,
  context,
  status,
  trail,
  secondary,
  primary,
  banner,
  facts,
  empty,
  extraTabs = NO_EXTRA_TABS,
}: PersonaProfileProps) {
  const [params, setParams] = useSearchParams();
  // Before any research there is nothing for Research or Sources to show: only the Overview, which holds the
  // empty state, and the page's own areas, which do not wait for research (a persona's scorecards).
  const tabs = [...(subject.research ? PROFILE_TABS : PROFILE_TABS.slice(0, 1)), ...extraTabs];
  const tab = tabOf(params.get("tab"), tabs);
  const { research } = subject;
  // Said once: when the research's role summary says the same as the description, the summary stands for both.
  const showDescription =
    subject.description.trim() !== "" && subject.description.trim() !== research?.role_summary.trim();

  const overview = <Overview subject={subject} research={research} facts={facts} empty={empty} />;

  /** Keep the chosen tab in the address, beside whatever else it holds (the directory's destination project). */
  const choose = (next: string) =>
    setParams(
      (current) => {
        const updated = new URLSearchParams(current);
        updated.set("tab", next);
        return updated;
      },
      { replace: true },
    );

  return (
    <Stack gap="lg">
      {/* A profile, as of a real person: the portrait large at the top left, who they are beside it. */}
      <div className="persona-hero">
        <Portrait subject={subject} />
        <ScreenHeader
          label={label}
          title={characterLabel(subject.name, subject.character)}
          context={context}
          trail={trail}
          secondary={secondary}
          primary={primary}
        >
          <Stack gap="xs" className="persona-hero-text">
            {/* Each said once: where they work here; their part in the purchase, with what it means, and their
                default committee weight among the Overview's facts. */}
            {subject.segment && <Text tone="muted">{subject.segment}</Text>}
            {showDescription && (
              <Text as="p" className="persona-about">
                {subject.description}
              </Text>
            )}
            {status}
          </Stack>
        </ScreenHeader>
      </div>

      {banner}

      {research || extraTabs.length > 0 ? (
        <SectionTabs screen="Persona" sections={tabs} selected={tab} onChange={choose}>
          {tab === "overview" && overview}
          {research && tab === "research" && <ResearchTab research={research} />}
          {research && tab === "sources" && <SourcesTab research={research} />}
          {extraTabs.find((extra) => extra.id === tab)?.content}
        </SectionTabs>
      ) : (
        // Nothing to divide into tabs: the Overview alone, with the screen's explanation of research.
        overview
      )}
    </Stack>
  );
}
