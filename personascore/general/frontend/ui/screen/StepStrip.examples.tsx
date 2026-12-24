import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { StepStrip, type Step } from "./StepStrip";

// The new-persona wizard's five steps, as the gallery shows the strip at its start, middle and end.
const STEPS: Step[] = [
  { id: "start", label: "Start", href: "#start" },
  { id: "who", label: "Who they are", href: "#who" },
  { id: "buying", label: "Their part in buying", href: "#buying" },
  { id: "research", label: "What to research", href: "#research" },
  { id: "review", label: "Review", href: "#review" },
];

export default {
  component: "StepStrip",
  group: "screen",
  description: "Where a person is in a flow of a few steps; done steps link back.",
  examples: [
    {
      name: "Midway",
      note: "Two steps done (links back), the third current, two to come (inert).",
      render: () => <StepStrip label="New persona" steps={STEPS} current="buying" done={["start", "who"]} />,
    },
    {
      name: "First step",
      render: () => <StepStrip label="New persona" steps={STEPS} current="start" done={[]} />,
    },
    {
      name: "Back on an earlier step",
      note: "The person returned to step two; the steps done after it still link.",
      render: () => <StepStrip label="New persona" steps={STEPS} current="who" done={["start", "who", "buying"]} />,
    },
    {
      name: "Any order",
      note: "Every step already has an answer, so each one can be opened at once.",
      render: () => <StepStrip label="Judge" steps={STEPS} current="who" done={["start"]} anyOrder />,
    },
  ],
} satisfies ExampleSet;
