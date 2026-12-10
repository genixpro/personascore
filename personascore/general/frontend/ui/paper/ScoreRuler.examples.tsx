import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { ScoreRuler } from "./ScoreRuler";
import { Sheet } from "./Sheet";

export default {
  component: "ScoreRuler",
  group: "paper",
  description: "A score on a calibrated 0–100 ruler with its range and the blocking line, always beside its figures.",
  examples: [
    {
      name: "Score ruler",
      note: "Ticks every ten, the blocking line dashed, the range as a band, the score as a mark. Always beside the figures.",
      render: () => (
        <Sheet as="div">
          <Stack gap="md">
            <ScoreRuler score={74} low={68} high={79} line={60} scale />
            <ScoreRuler score={41} low={35} high={46} line={60} />
            <ScoreRuler score={88} low={82} high={93} line={60} />
          </Stack>
        </Sheet>
      ),
    },
    {
      name: "Before and after",
      note: "An earlier reading drawn faintly beneath the current one: a real rise, then one within noise.",
      render: () => (
        <Sheet as="div">
          <Stack gap="md">
            <ScoreRuler score={79} low={74} high={83} previous={{ score: 52, low: 46, high: 57 }} line={60} scale />
            <ScoreRuler score={73} low={68} high={78} previous={{ score: 70, low: 64, high: 75 }} line={60} />
          </Stack>
        </Sheet>
      ),
    },
  ],
} satisfies ExampleSet;
