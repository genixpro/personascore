import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { ScoreFigure } from "./ScoreReading";

export default {
  component: "ScoreReading",
  group: "screen",
  description: "A graded result with its range and measured agreement.",
  examples: [
    {
      name: "Three gradings",
      render: () => <ScoreFigure score={72} low={68} high={76} agreement={{ samples: 3, sd: 4, level: 2 }} />,
    },
    { name: "Single grading", render: () => <ScoreFigure score={0} low={0} high={0} /> },
  ],
} satisfies ExampleSet;
