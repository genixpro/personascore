/**
 * A shared persona as one compact panel, the same on the sharing screen (before it is submitted) and the moderation
 * screen (before it is approved). Built from the profile's own pieces (docs/design/persona-page.md), so what a
 * publisher sends and a reviewer approves reads as the listing will: the portrait and who they are, the role
 * summary, every section the research was asked for with all its findings and guesses, and every source.
 *
 * No tabs and no outline: a reviewer reads all of it, top to bottom, and several previews can share one screen.
 */
import type { DirectoryDetail, ResearchReportOut } from "@/general/frontend/backend_api/types";
import { characterLabel } from "@/general/frontend/ui/display/Chips";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Text } from "@/general/frontend/ui/layout/Text";
import { claimSections, publisherLine, roleLabel } from "../format";
import { RoleSummary } from "./evidence";
import { Portrait } from "./Portrait";
import { MarksKey, ResearchSectionBody } from "./ResearchTab";
import { SourcesTab } from "./SourcesTab";
import "./profile.css";

/** The preview: who the persona is, then its research, or a line saying there is none yet. */
export function ProfilePreview({ profile }: { profile: DirectoryDetail }) {
  return (
    <Panel>
      <Stack gap="lg">
        <div className="persona-preview-head">
          <Portrait subject={profile} size="sm" />
          <Stack gap="2xs">
            <Text as="p" size="lg" weight="semibold">
              {characterLabel(profile.name, profile.character)}
            </Text>
            <Text tone="muted">{[profile.segment, roleLabel(profile.buying_role)].filter(Boolean).join(" · ")}</Text>
            <Text tone="muted" size="sm">
              {publisherLine(profile)}
            </Text>
          </Stack>
        </div>
        {profile.description.trim() && profile.description.trim() !== profile.research?.role_summary.trim() && (
          <Text as="p" className="persona-about">
            {profile.description}
          </Text>
        )}
        {profile.research ? <ResearchRecord research={profile.research} /> : <Text>No research yet.</Text>}
      </Stack>
    </Panel>
  );
}

/** The whole research on one page: the role, the key to the marks, each chosen section in full, the sources. */
export function ResearchRecord({ research }: { research: ResearchReportOut }) {
  return (
    <Stack gap="lg">
      <RoleSummary research={research} level={3} />
      <MarksKey />
      {claimSections(research).map((section) => (
        <ResearchSectionBody key={section.id} section={section} research={research} level={3} anchored={false} />
      ))}
      <SourcesTab research={research} level={3} />
    </Stack>
  );
}
