/** Show each maker's character at every level and size, and the meter and blocks that go with it. */
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Text } from "@/general/frontend/ui/layout/Text";
import { EffortMeter, ModelFace, modelName, ScoreBlocks, WeightBar } from "./ModelFace";

const MODELS = ["gpt-6-luna", "claude-haiku-5-5", "gemini-3.1-flash-lite", "openai:operator-model"];
const LEVELS = ["low", "medium", "high", "xhigh", "max"];

export default {
  component: "ModelFace",
  group: "display",
  description:
    "A grading model's character, with the meter for how hard it thinks and a block for each score it gives.",
  examples: [
    {
      name: "A panel",
      note: "The name always stands beside the character. A model without a known maker gets its initial.",
      render: () => (
        <Stack gap="sm">
          {MODELS.map((model, i) => (
            <Inline key={model} gap="md">
              <ModelFace model={model} effort="medium" />
              <Text weight="semibold">{modelName(model)}</Text>
              <EffortMeter effort="medium" />
              <ScoreBlocks model={model} count={i + 1} />
            </Inline>
          ))}
        </Stack>
      ),
    },
    {
      name: "Thinking levels",
      note: "The eyes open wider and the meter fills. Three levels are usual; the last two add a bar each.",
      render: () => (
        <Inline gap="lg">
          {LEVELS.map((level) => (
            <Stack key={level} gap="xs" align="center">
              <ModelFace model="gpt-6-luna" effort={level} size="lg" />
              <EffortMeter effort={level} stacked />
            </Stack>
          ))}
        </Inline>
      ),
    },
    {
      name: "Sizes",
      note: "sm in a list of figures, md in a row, lg where the model is being chosen.",
      render: () => (
        <Inline gap="md">
          {(["sm", "md", "lg"] as const).map((size) => (
            <ModelFace key={size} model="claude-haiku-5-5" effort="high" size={size} />
          ))}
        </Inline>
      ),
    },
    {
      name: "Weight",
      note: "One bar split by how much each model counts. The shares are listed in words beside it.",
      render: () => <WeightBar parts={MODELS.map((model, i) => ({ key: model, model, weight: MODELS.length - i }))} />,
    },
  ],
} satisfies ExampleSet;
