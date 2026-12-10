import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Inline } from "@/general/frontend/ui/layout/Layout";
import { PersonaChip, ChangeTag, OutOfDateTag, SeverityChip, StatusMark, Value } from "./Chips";

export default {
  component: "Chips",
  group: "display",
  description: "Severity, status, change and freshness. Always a word with the colour, never colour alone.",
  examples: [
    {
      name: "Persona identities",
      render: () => (
        <Inline>
          <PersonaChip name="Head of Product" color="coral" />
          <PersonaChip name="Finance" color="teal" />
          <PersonaChip name="Founder" color="butter" />
          <PersonaChip name="Engineering" color="lilac" />
          <PersonaChip name="Director of customer experience and operations" color="coral" />
          <PersonaChip name="Directory preview" />
        </Inline>
      ),
    },
    {
      name: "Severity",
      note: "Red is High only; sun is a fill for Medium only.",
      render: () => (
        <Inline gap="sm">
          <SeverityChip severity="high" />
          <SeverityChip severity="medium" />
          <SeverityChip severity="low" />
        </Inline>
      ),
    },
    {
      name: "Status",
      note: "A glyph and a word in one of four tones: holds is the brand's green, the rest stay neutral.",
      render: () => (
        <Inline gap="sm">
          <StatusMark tone="holds">Well evidenced</StatusMark>
          <StatusMark tone="open">Partly evidenced</StatusMark>
          <StatusMark tone="not-hold">Contradicted</StatusMark>
          <StatusMark tone="neutral">Hypothesis</StatusMark>
        </Inline>
      ),
    },
    {
      name: "Change and freshness",
      render: () => (
        <Inline gap="sm">
          <ChangeTag change="new" />
          <ChangeTag change="changed" />
          <OutOfDateTag stale what="scorecard" />
        </Inline>
      ),
    },
    {
      name: "Values",
      note: "A value with a digit is set in the figures face.",
      render: () => (
        <Inline gap="md" align="baseline">
          <Value>$212,000</Value>
          <Value>Present</Value>
        </Inline>
      ),
    },
  ],
} satisfies ExampleSet;
