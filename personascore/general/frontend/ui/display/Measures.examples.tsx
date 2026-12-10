/** Show both glyph scales in full, at every size, and the marks that frame them. */
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Text } from "@/general/frontend/ui/layout/Text";
import {
  CONFIDENCE_LEVELS,
  ConfidenceGlyph,
  ConfidenceMark,
  type MeasureSize,
  SCORE_LEVEL_FLOORS,
  ScoreGlyph,
  ScoreMark,
} from "./Measures";

const SIZES: MeasureSize[] = ["sm", "md", "lg", "xl"];

export default {
  component: "Measures",
  group: "display",
  description: "The score dial and the confidence diamond: two glyph scales, and the marks that frame them.",
  examples: [
    {
      name: "Score scale",
      note: "Thirteen levels: three under 50, then one every five points. Each is shown at its lowest score.",
      render: () => (
        <Inline gap="md" wrap>
          {SCORE_LEVEL_FLOORS.map((floor) => (
            <ScoreMark key={floor} score={floor} size="lg" />
          ))}
        </Inline>
      ),
    },
    {
      name: "Confidence scale",
      note: "Five levels: the diamond takes shape as confidence grows.",
      render: () => (
        <Inline gap="lg" wrap>
          {CONFIDENCE_LEVELS.map((level) => (
            <ConfidenceMark key={level} level={level} size="lg" />
          ))}
        </Inline>
      ),
    },
    {
      name: "Sizes",
      note: "sm in a table row, md on a line of text, lg in a card, xl as a headline.",
      render: () => (
        <Stack gap="md">
          <Inline gap="lg">
            {SIZES.map((size) => (
              <ScoreMark key={size} score={72} size={size} />
            ))}
          </Inline>
          <Inline gap="lg">
            {SIZES.map((size) => (
              <ConfidenceMark key={size} level={4} size={size} />
            ))}
          </Inline>
        </Stack>
      ),
    },
    {
      name: "Framed",
      note: "A chip, for a mark that stands alone. A score can carry its confidence in the same mark.",
      render: () => (
        <Inline gap="md" wrap>
          <ScoreMark score={58} framed size="sm" />
          <ScoreMark score={72} framed />
          <ConfidenceMark level={2} framed />
          <ScoreMark score={86} confidence={4} framed />
          <ScoreMark score={93} confidence={5} framed size="lg" />
        </Inline>
      ),
    },
    {
      name: "On a line and glyph alone",
      note: "The mark takes the ink of its line. Drawn without its figure or word, it is still read out in full.",
      render: () => (
        <Stack gap="sm">
          <Text>
            Dana, the budget holder, gives this page <ScoreMark score={64} confidence={3} /> and Sam gives it{" "}
            <ScoreMark score={81} confidence={5} />.
          </Text>
          <Inline gap="md">
            <ScoreMark score={41} figure={false} />
            <ScoreMark score={77} figure={false} />
            <ConfidenceMark level={1} word={false} />
            <ConfidenceMark level={5} word={false} />
          </Inline>
          <Inline gap="sm">
            <ScoreGlyph score={100} size="xl" />
            <ConfidenceGlyph level={5} size="xl" />
          </Inline>
        </Stack>
      ),
    },
  ],
} satisfies ExampleSet;
