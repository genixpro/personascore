import { useState } from "react";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Text } from "@/general/frontend/ui/layout/Text";
import { SectionTabs } from "./SectionTabs";

const SECTIONS = [
  { id: "own", label: "Your site" },
  { id: "competitors", label: "Competitors" },
];

/** Two sections on one page; the selection lives in state here, in the URL on a screen. */
function ScoreSections() {
  const [section, setSection] = useState("own");
  return (
    <SectionTabs screen="Scores" sections={SECTIONS} selected={section} onChange={setSection}>
      <Text tone="muted">
        {section === "own" ? "How each persona scores your site." : "How each persona scores the alternatives."}
      </Text>
    </SectionTabs>
  );
}

export default {
  component: "SectionTabs",
  group: "screen",
  description: "A screen's sections sharing one page, drawn exactly like SectionNav's links.",
  examples: [{ name: "Scores", render: () => <ScoreSections /> }],
} satisfies ExampleSet;
