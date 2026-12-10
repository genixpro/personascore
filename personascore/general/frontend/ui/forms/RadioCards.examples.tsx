import { useState } from "react";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { RadioCards, type RadioCardOption } from "./RadioCards";

// A persona's part in buying and how much its view counts, as the wizard's third step asks them.
const ROLES: RadioCardOption[] = [
  { value: "decider", label: "Decision maker", description: "Signs off the purchase and owns the budget" },
  { value: "champion", label: "Champion", description: "Pushes for it inside the team" },
  { value: "user", label: "Everyday user", description: "Uses it daily but does not choose it" },
  { value: "blocker", label: "Gatekeeper", description: "Can stop it: security, legal or IT", isDisabled: true },
];

const WEIGHTS: RadioCardOption[] = [
  { value: "low", label: "Light", description: "Worth hearing" },
  { value: "normal", label: "Normal", description: "Counts like the others" },
  { value: "high", label: "Heavy", description: "Their view decides ties" },
];

/** Cards over local state, as a form would use them. */
function Pick({ options, initial, error }: { options: RadioCardOption[]; initial: string | null; error?: string }) {
  const [value, setValue] = useState(initial);
  return (
    <RadioCards
      label="Their part in buying"
      description="Pick the one that fits best."
      options={options}
      value={value}
      onChange={setValue}
      isRequired
      errorMessage={value ? undefined : error}
    />
  );
}

export default {
  component: "RadioCards",
  group: "forms",
  description: "One choice from a few, each a card with a label and a line.",
  examples: [
    {
      name: "Chosen",
      note: "Arrow keys move the choice; the fourth card is disabled.",
      render: () => <Pick options={ROLES} initial="champion" />,
    },
    { name: "Three across", render: () => <Pick options={WEIGHTS} initial="normal" /> },
    {
      name: "Missing choice",
      note: "The caller shows the error once the person tries to go on.",
      render: () => <Pick options={ROLES} initial={null} error="Choose their part in buying." />,
    },
  ],
} satisfies ExampleSet;
