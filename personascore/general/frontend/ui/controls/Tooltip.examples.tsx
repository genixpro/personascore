import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Button } from "./Button";
import { Hint } from "./Tooltip";

export default {
  component: "Hint",
  group: "controls",
  description: "A short explanation on hover and keyboard focus. For one-off labels, not tags on every row.",
  examples: [
    {
      name: "On a button",
      note: "Hover or tab to the button.",
      render: () => (
        <Hint text="Starts a pass over every changed document.">
          <Button>Re-check now</Button>
        </Hint>
      ),
    },
  ],
} satisfies ExampleSet;
