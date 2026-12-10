/**
 * The profile's Sources tab: every page the research cites, numbered as on the findings' chips, with a filter for
 * the first-hand ones, then the web searches that found them behind a disclosure.
 */
import { useState } from "react";
import type { ResearchReportOut } from "@/general/frontend/backend_api/types";
import { Disclosure } from "@/general/frontend/ui/collections/Disclosure";
import { ToggleButton } from "@/general/frontend/ui/controls/ToggleButton";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Rows, Panel } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Text } from "@/general/frontend/ui/layout/Text";
import { SourceRow } from "./evidence";

/** The Sources tab; `level` is its heading's, lower when the list ends a preview rather than fills a tab. */
export function SourcesTab({ research, level = 2 }: { research: ResearchReportOut; level?: 2 | 3 }) {
  const [firstHandOnly, setFirstHandOnly] = useState(false);
  // Numbered before filtering, so a source keeps the number its chips carry whichever list is shown.
  const numbered = research.sources.map((source, index) => ({ source, n: index + 1 }));
  // The provider may run the same search twice: each is keyed by its text and which time it was run.
  const runs = new Map<string, number>();
  const searches = research.searches.map((search) => {
    const time = (runs.get(search) ?? 0) + 1;
    runs.set(search, time);
    return { key: `${time}:${search}`, search };
  });
  const shown = firstHandOnly ? numbered.filter(({ source }) => source.kind === "practitioner_account") : numbered;
  return (
    <Stack gap="xl">
      <Section
        title="Sources"
        level={level}
        count={research.sources.length}
        note="Every page the research cites. The numbers are the ones on the findings' chips."
        actions={
          <ToggleButton isSelected={firstHandOnly} onChange={setFirstHandOnly}>
            First-hand only
          </ToggleButton>
        }
      >
        {shown.length === 0 ? (
          <Text as="p" tone="muted">
            {firstHandOnly ? "None of the cited pages is first-hand." : "The research cites no pages."}
          </Text>
        ) : (
          <Panel padding="none">
            <Rows as="ol">
              {shown.map(({ source, n }) => (
                <li key={source.id}>
                  <SourceRow source={source} n={n} />
                </li>
              ))}
            </Rows>
          </Panel>
        )}
      </Section>

      {research.searches.length > 0 && (
        // Closed until asked for: how the pages were found matters less than what they say.
        <Disclosure title={`Web searches run (${research.searches.length})`}>
          <Stack as="ul" gap="2xs" className="research-searches">
            {searches.map(({ key, search }) => (
              <li key={key}>
                <Text tone="muted" size="sm">
                  {search}
                </Text>
              </li>
            ))}
          </Stack>
        </Disclosure>
      )}
    </Stack>
  );
}
