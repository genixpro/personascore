/** Project personas can change modules, and shared profiles can show what their published research covered. */
import { useState } from "react";
import type { ResearchModule } from "@/general/frontend/backend_api/types";
import { QuotedAction } from "@/general/frontend/billing/QuotedAction";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Fact, Facts, Text } from "@/general/frontend/ui/layout/Text";
import { RESEARCH_SECTIONS } from "../format";
import { ResearchModules } from "../ResearchModules";

export const RESEARCH_SETTINGS_TAB = { id: "research-settings", label: "Research settings" };

interface Props {
  project: string;
  persona: string;
  saved: ResearchModule[];
  active: boolean;
  saving: boolean;
  onSave: (quote: string, sections: ResearchModule[]) => Promise<void>;
}

/** Edit a draft and save the whole selection with the confirmed run. */
export function ResearchSettingsTab({ project, persona, saved, active, saving, onSave }: Props) {
  const [draft, setDraft] = useState(saved);
  const changed = draft.length !== saved.length || draft.some((module) => !saved.includes(module));
  return (
    <Panel>
      <Stack gap="md">
        <ResearchModules
          label="Research modules"
          description="Saving your changes starts research in the background. You can leave this page while it runs."
          sections={draft}
          onChange={setDraft}
          isDisabled={active || saving}
        />
        {active ? (
          <Text size="sm" tone="muted">
            You can change modules when the current run finishes.
          </Text>
        ) : (
          <Inline>
            {changed && draft.length >= 2 ? (
              <QuotedAction
                key={draft.join(",")}
                project={project}
                request={{ pricing_target: { kind: "persona_research", persona_id: persona } }}
                label="Review price and save"
                confirmLabel="Save and research"
                onConfirm={(quote) => onSave(quote, draft)}
              />
            ) : (
              <Button variant="pri" isDisabled>
                Review price and save
              </Button>
            )}
          </Inline>
        )}
      </Stack>
    </Panel>
  );
}

/** Show coverage of the published evidence, without exposing the source workspace's settings. */
export function PublishedResearchModules({ sections }: { sections: ResearchModule[] | undefined }) {
  return (
    <Panel>
      <Stack gap="md">
        <Text as="p">
          {sections ? "Modules covered by the published research." : "This persona has no published research."} Make an
          editable copy to choose modules for your project.
        </Text>
        {sections && (
          <Facts layout="side">
            {RESEARCH_SECTIONS.map((module) => (
              <Fact key={module.id} label={module.title}>
                {sections.includes(module.id) ? "Included" : "Not included"}
              </Fact>
            ))}
          </Facts>
        )}
      </Stack>
    </Panel>
  );
}
