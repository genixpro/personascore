/**
 * The published figures of a persona's psychographics section: trait ratings on their publisher's scale and survey
 * shares, grouped by what they measure. Each figure says whose population it describes, whether that is the
 * audience itself or a broader one, and the page it came from. The section's qualitative findings are ordinary
 * claims, shown above these by ResearchSectionBody.
 */
import type {
  PsychographicDimension,
  PsychographicMeasure,
  PsychographicObservation,
  ResearchReportOut,
} from "@/general/frontend/backend_api/types";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Text } from "@/general/frontend/ui/layout/Text";
import { SourceChips, sourceNumbering } from "./evidence";
import "./psychographics.css";

// In the order a reader meets them: how they work, what they need from work, then what surveys say they think.
const DIMENSIONS: Record<PsychographicDimension, string> = {
  work_style: "Work styles",
  work_value: "Work values",
  interest: "Interests",
  attitude: "Attitudes",
  priority: "Priorities",
};

const number = new Intl.NumberFormat("en", { maximumFractionDigits: 2 });

/** The figure as words: "92 on a scale of 0 to 100", or "41%". */
export function figureValue(data: PsychographicMeasure): string {
  if (data.kind === "share" || !data.scale) return `${number.format(data.value)}%`;
  return `${number.format(data.value)} on a scale of ${number.format(data.scale.low)} to ${number.format(data.scale.high)}`;
}

/** Where the figure falls between the ends of its scale, from 0 to 1. */
function position(data: PsychographicMeasure): number {
  const low = data.scale?.low ?? 0;
  const high = data.scale?.high ?? 100;
  return Math.min(1, Math.max(0, (data.value - low) / (high - low)));
}

/** The figures of one research, under a heading for each dimension that has any. */
export function Psychographics({ research, level }: { research: ResearchReportOut; level: 2 | 3 }) {
  const figures = research.psychographics ?? [];
  const sourcesOf = sourceNumbering(research);
  const dimensions = (Object.keys(DIMENSIONS) as PsychographicDimension[]).filter((dimension) =>
    figures.some((figure) => figure.data.dimension === dimension),
  );
  return (
    <Stack gap="md">
      {dimensions.map((dimension) => (
        <Section key={dimension} title={DIMENSIONS[dimension]} level={level === 2 ? 3 : 4}>
          <Panel padding="md">
            <Stack as="ul" gap="md" className="psychographic-figures" aria-label={DIMENSIONS[dimension]}>
              {figures
                .filter((figure) => figure.data.dimension === dimension)
                .map((figure) => (
                  <Figure key={figure.data.trait} figure={figure} sources={sourcesOf(figure.source_ids)} />
                ))}
            </Stack>
          </Panel>
        </Section>
      ))}
    </Stack>
  );
}

function Figure({
  figure,
  sources,
}: {
  figure: PsychographicObservation;
  sources: ReturnType<ReturnType<typeof sourceNumbering>>;
}) {
  const { data } = figure;
  const broader = data.coverage === "broader";
  return (
    <li className="psychographic-figure">
      <Text size="sm" weight="semibold">
        {data.trait}
      </Text>
      <span className="psychographic-track" aria-hidden="true">
        <span className="psychographic-fill" style={{ width: `${position(data) * 100}%` }} />
      </span>
      <Text size="sm" className="psychographic-value">
        {figureValue(data)}
      </Text>
      <Inline gap="xs" className="psychographic-meta">
        <StatusMark tone={broader ? "open" : "holds"}>{broader ? "Broader population" : "Published"}</StatusMark>
        <Text size="sm" tone="muted">
          {[data.population, data.geography, data.year, data.denominator && `n = ${number.format(data.denominator)}`]
            .filter(Boolean)
            .join(" · ")}
        </Text>
        <SourceChips sources={sources} />
      </Inline>
    </li>
  );
}
