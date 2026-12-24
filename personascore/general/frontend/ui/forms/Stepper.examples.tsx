import { useState } from "react";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Stepper } from "./Stepper";

function Example({ start }: { start: number }) {
  const [value, setValue] = useState(start);
  return <Stepper label="Scores" value={value} min={1} max={20} onChange={setValue} />;
}

export default {
  component: "Stepper",
  group: "forms",
  description: "A small whole number with a button either side, for a count people nudge while watching what changes.",
  examples: [
    { name: "In range", note: "The number can also be typed.", render: () => <Example start={3} /> },
    { name: "At the smallest", note: "The button that cannot go further is off.", render: () => <Example start={1} /> },
  ],
} satisfies ExampleSet;
