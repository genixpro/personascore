import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Stat } from "./Stat";

export default {
  component: "Stat",
  group: "display",
  description: "The one figure a screen is about, large, with its label, a note and what to do about it.",
  examples: [
    {
      name: "Featured, with an action",
      note: "At most one featured surface per view.",
      render: () => (
        <Stat
          featured
          label="Credits available"
          value="8"
          note="Your first persona research is free."
          actions={<Button variant="pri">Buy credits</Button>}
        />
      ),
    },
    {
      name: "Plain",
      render: () => <Stat label="Spent this month" value="142" note="Across 3 projects." />,
    },
  ],
} satisfies ExampleSet;
