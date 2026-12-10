import { useState } from "react";
import type { Key } from "react-aria-components";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Segmented, ToggleButton } from "./ToggleButton";

function Outcome() {
  const [value, setValue] = useState<Key | null>("all");
  return (
    <Segmented aria-label="Filter by outcome" value={value} onChange={setValue}>
      <ToggleButton id="all">All</ToggleButton>
      <ToggleButton id="conflicting">Conflicting</ToggleButton>
      <ToggleButton id="tied">Tied</ToggleButton>
      <ToggleButton id="none" isDisabled>
        Unavailable
      </ToggleButton>
    </Segmented>
  );
}

function Theme() {
  const [on, setOn] = useState(false);
  return (
    <ToggleButton look="link" isSelected={on} onChange={setOn}>
      Dark theme
    </ToggleButton>
  );
}

export default {
  component: "ToggleButton",
  group: "controls",
  description: "A button that stays pressed; Segmented is one choice from a few, side by side.",
  examples: [
    { name: "Segmented", note: "Arrow keys move between options.", render: () => <Outcome /> },
    { name: "On and off", note: "Announced as pressed or not.", render: () => <Theme /> },
  ],
} satisfies ExampleSet;
