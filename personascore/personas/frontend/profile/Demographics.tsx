import type {
  DemographicDistribution,
  DemographicForecast,
  DemographicGroup,
  DemographicInterval,
  DemographicMetric,
  DemographicObservation,
  DemographicStatistic,
  ResearchReportOut,
} from "@/general/frontend/backend_api/types";
import { Disclosure } from "@/general/frontend/ui/collections/Disclosure";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Text } from "@/general/frontend/ui/layout/Text";
import { Assessment, SourceChips, sourceNumbering } from "./evidence";
import "./demographics.css";

// Keep the most requested distributions at the top of the profile.
const METRICS: Record<DemographicMetric, string> = {
  age: "Age distribution",
  sex: "Sex breakdown",
  gender: "Gender breakdown",
  education: "Education",
  seniority: "Seniority",
  // Employer and labor-market metrics follow the individual measures.
  team_size: "Team size",
  employer_industry: "Employer industry",
  employer_size: "Employer size",
  pay: "Pay",
  employment_count: "Employment",
  employment_outlook: "Employment outlook",
};

const number = new Intl.NumberFormat("en", { maximumFractionDigits: 4 });
const formatShare = (value: number) => `${number.format(value)}%`;
const formatNumber = (value: number) => number.format(value);

function range(interval: DemographicInterval, format: (value: number) => string): string {
  const name =
    interval.kind === "model_range"
      ? "Model range"
      : interval.kind === "confidence"
        ? `${interval.level}% confidence interval`
        : "Published range";
  return `${name} · ${format(interval.lower)} to ${format(interval.upper)}`;
}

// A missing or suppressed cell has no bar. A published zero is still a recorded value.
function groupValue(group: DemographicGroup): string {
  if (group.state === "suppressed") return "Suppressed";
  return group.value === null ? "Unavailable" : formatShare(group.value);
}

function Shares({ data }: { data: DemographicDistribution }) {
  const groups = ["education", "seniority", "employer_industry"].includes(data.metric)
    ? [...data.groups].sort((a, b) => (b.value ?? -1) - (a.value ?? -1))
    : data.groups;
  const stacked =
    ["sex", "gender"].includes(data.metric) &&
    data.complete &&
    groups.every((group) => group.value !== null && !group.interval);
  // All bars and whiskers in a distribution share the same scale.
  const maximum = Math.min(
    100,
    Math.max(10, Math.ceil(Math.max(...groups.map((group) => group.interval?.upper ?? group.value ?? 0)) / 10) * 10),
  );
  return (
    <Stack gap="sm">
      {stacked && (
        <div className="demographic-composition" aria-hidden="true">
          {groups.map((group) => (
            <span key={group.label} style={{ flexGrow: group.value ?? 0 }} />
          ))}
        </div>
      )}
      <ul
        className={stacked ? "demographic-legend" : "demographic-shares"}
        aria-label="Share of the measured population"
      >
        {groups.map((group) => (
          <li key={group.label}>
            <Text size="sm">{group.label}</Text>
            {!stacked && group.value !== null && (
              <span className="demographic-track" aria-hidden="true">
                <span
                  className="demographic-fill"
                  data-modeled={group.state === "modeled" || undefined}
                  style={{ width: `${(group.value / maximum) * 100}%` }}
                />
                {group.interval && (
                  <span
                    className="demographic-whisker"
                    style={{
                      left: `${(group.interval.lower / maximum) * 100}%`,
                      width: `${((group.interval.upper - group.interval.lower) / maximum) * 100}%`,
                    }}
                  />
                )}
              </span>
            )}
            <Text size="sm" className="demographic-share-value">
              {groupValue(group)}
            </Text>
            {group.interval && (
              <Text size="sm" tone="muted" className="demographic-interval">
                {range(group.interval, formatShare)}
              </Text>
            )}
          </li>
        ))}
      </ul>
      {/* Keep the axis under the track, aligned independently from labels and values. */}
      {!stacked && (
        <div className="demographic-axis" aria-hidden="true">
          <Inline justify="between">
            <Text size="sm" tone="muted">
              0%
            </Text>
            <Text size="sm" tone="muted">
              {formatShare(maximum)}
            </Text>
          </Inline>
        </div>
      )}
      {!data.complete && (
        <Text size="sm" tone="muted">
          Partial breakdown
        </Text>
      )}
    </Stack>
  );
}

function statisticFormat(data: DemographicStatistic): (value: number) => string {
  const currency = data.currency;
  return currency ? (value) => `${currency} ${formatNumber(value)}` : formatNumber;
}

function Statistic({ data }: { data: DemographicStatistic }) {
  const format = statisticFormat(data);
  return (
    <Stack gap="2xs">
      <Text size="xl" weight="semibold">
        {format(data.value)}
      </Text>
      <Text size="sm" tone="muted">
        {data.unit === "people"
          ? "People employed"
          : `${data.statistic === "median" ? "Median" : "Mean"} pay per ${data.pay_period}`}
      </Text>
      {data.interval && (
        <Text size="sm" tone="muted">
          {range(data.interval, format)}
        </Text>
      )}
    </Stack>
  );
}

function Outlook({ data }: { data: DemographicForecast }) {
  const series = data.series ?? [];
  // Anchor the trend at zero and include every reported interval in the vertical scale.
  const low = Math.min(0, ...series.map((point) => point.interval?.lower ?? point.value));
  const high = Math.max(0, ...series.map((point) => point.interval?.upper ?? point.value));
  const first = series[0]?.year ?? data.base_year;
  const last = series.at(-1)?.year ?? data.horizon_year;
  const x = (year: number) => 8 + ((year - first) / Math.max(1, last - first)) * 184;
  const y = (value: number) => 60 - ((value - low) / (high - low || 1)) * 52;
  return (
    <Stack gap="xs">
      <Text size="xl" weight="semibold">
        {data.value > 0 ? "+" : ""}
        {formatShare(data.value)}
      </Text>
      <Text size="sm" tone="muted">
        Projected change · {data.base_year}–{data.horizon_year}
      </Text>
      {data.interval && (
        <Text size="sm" tone="muted">
          {range(data.interval, formatShare)}
        </Text>
      )}
      {series.length > 1 && (
        <div>
          <svg
            className="demographic-trend"
            viewBox="0 0 200 68"
            preserveAspectRatio="none"
            role="img"
            aria-label={`Published projected percentage change, ${first} to ${last}`}
          >
            <line x1="0" x2="200" y1={y(0)} y2={y(0)} className="demographic-zero" />
            <polyline points={series.map((point) => `${x(point.year)},${y(point.value)}`).join(" ")} />
            {series.map(
              (point) =>
                point.interval && (
                  <line
                    key={point.year}
                    x1={x(point.year)}
                    x2={x(point.year)}
                    y1={y(point.interval.lower)}
                    y2={y(point.interval.upper)}
                  />
                ),
            )}
          </svg>
          <Inline justify="between">
            <Text size="sm" tone="muted">
              {first}
            </Text>
            <Text size="sm" tone="muted">
              {last}
            </Text>
          </Inline>
        </div>
      )}
    </Stack>
  );
}

function Values({ observation }: { observation: DemographicObservation }) {
  const { data } = observation;
  const format = data.kind === "statistic" ? statisticFormat(data) : formatShare;
  // Reuse the labels, units, and uncertainty from the charts in the exact-values table.
  const rows =
    "groups" in data
      ? data.groups.map((group) => ({ label: group.label, value: groupValue(group), interval: group.interval }))
      : [
          {
            label:
              data.kind === "forecast" ? `${data.base_year}–${data.horizon_year} projection` : METRICS[data.metric],
            value: format(data.value),
            interval: data.interval,
          },
          ...(data.kind === "forecast" ? (data.series ?? []) : []).map((point) => ({
            label: String(point.year),
            value: format(point.value),
            interval: point.interval,
          })),
        ];
  const uncertain = rows.some((row) => row.interval);
  return (
    <Disclosure title="Exact values" look="link">
      <table className="demographic-values" aria-label={`${METRICS[data.metric]} exact values`}>
        <thead>
          <tr>
            <th scope="col">Group or measure</th>
            <th scope="col">Value</th>
            {uncertain && <th scope="col">Uncertainty</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.label}>
              <th scope="row">{row.label}</th>
              <td>{row.value}</td>
              {uncertain && <td>{row.interval ? range(row.interval, format) : "—"}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </Disclosure>
  );
}

export function Demographics({ research, level }: { research: ResearchReportOut; level: 2 | 3 }) {
  const observations = research.demographics ?? [];
  const sourcesOf = sourceNumbering(research);
  // An exhaustive metric list makes unavailable measurements explicit rather than silently hiding them.
  const absent = Object.entries(METRICS).filter(([metric]) => !observations.some(({ data }) => data.metric === metric));
  if (!observations.length) {
    return (
      <Panel padding="md">
        <Text as="p" tone="muted">
          No usable demographic data was found.
        </Text>
      </Panel>
    );
  }
  return (
    <Stack gap="md">
      {observations.map((observation) => {
        const { data, model } = observation;
        const years =
          data.end_year && data.end_year !== data.start_year ? `${data.start_year}–${data.end_year}` : data.start_year;
        const status = model ? "Modeled estimate" : data.coverage === "broader" ? "Broader population" : "Published";
        return (
          <Section title={METRICS[data.metric]} key={data.metric} level={level === 2 ? 3 : 4}>
            <Panel padding="md">
              <Stack gap="sm">
                <Inline gap="xs">
                  <StatusMark tone={model || data.coverage === "broader" ? "open" : "holds"}>{status}</StatusMark>
                  <Text size="sm" tone="muted">
                    {data.population} · {data.geography} · {years}
                    {data.denominator ? ` · n = ${number.format(data.denominator)}` : ""}
                  </Text>
                </Inline>
                <Assessment assessment={model?.confidence} />
                {"groups" in data ? (
                  <Shares data={data} />
                ) : data.kind === "forecast" ? (
                  <Outlook data={data} />
                ) : (
                  <Statistic data={data} />
                )}
                <Assessment assessment={model?.confidence} />
                <Values observation={observation} />
                <SourceChips sources={sourcesOf(observation.source_ids)} />
                {model && (
                  <Disclosure title="How this was estimated" look="link">
                    <Stack gap="xs">
                      <Text as="p" size="sm">
                        The published audience shares are kept. The remainder is allocated using the proportions for{" "}
                        {model.reference.population} in the same period and geography. Model ranges show the amounts
                        each group could have based on the published audience shares alone.
                      </Text>
                      <SourceChips sources={sourcesOf(model.reference_source_ids)} />
                    </Stack>
                  </Disclosure>
                )}
              </Stack>
            </Panel>
          </Section>
        );
      })}
      {absent.length > 0 && (
        <Panel padding="md">
          <Text as="p" size="sm" tone="muted">
            No usable data for {absent.map(([, title]) => title.toLowerCase()).join(", ")}.
          </Text>
        </Panel>
      )}
    </Stack>
  );
}

export function DemographicSummary({ research }: { research: ResearchReportOut }) {
  // The overview links to the complete Research section after the first two available measures.
  const selected = (research.demographics ?? []).slice(0, 2);
  if (!selected.length)
    return (
      <Text as="p" size="sm" tone="muted">
        No usable demographic data was found.
      </Text>
    );
  return (
    <Stack gap="sm">
      {selected.map(({ data, model }) => (
        <Stack key={data.metric} gap="2xs">
          <Text size="sm" weight="semibold">
            {METRICS[data.metric]}
          </Text>
          <Text size="sm" tone="muted">
            {model ? "Modeled estimate" : data.coverage === "broader" ? "Broader population" : "Published"}
            {" · "}
            {data.population}
          </Text>
          <Assessment assessment={model?.confidence} />
          {"groups" in data ? (
            <Text size="sm">
              {data.groups
                .filter((group) => group.value !== null)
                .slice(0, 3)
                .map((group) => `${group.label} ${groupValue(group)}`)
                .join(" · ")}
            </Text>
          ) : (
            <Text size="sm">
              {data.kind === "forecast" ? formatShare(data.value) : statisticFormat(data)(data.value)}
            </Text>
          )}
        </Stack>
      ))}
    </Stack>
  );
}
