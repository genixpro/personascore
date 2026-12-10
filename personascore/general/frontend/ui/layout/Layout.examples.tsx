import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Columns, Grid, Inline, Spacer, Stack } from "./Layout";
import { Panel } from "./Panel";
import { Text } from "./Text";

const box = (label: string) => (
  <Panel padding="sm">
    <Text size="sm">{label}</Text>
  </Panel>
);

export default {
  component: "Stack, Inline, Columns, Grid",
  group: "layout",
  description: "Layout boxes. Spacing is a size name from the tokens (2xs to 3xl), never typed.",
  examples: [
    {
      name: "Stack",
      note: "One under another; use it instead of margins.",
      render: () => (
        <Stack gap="sm">
          {box("First")}
          {box("Second")}
          {box("Third")}
        </Stack>
      ),
    },
    {
      name: "Inline with Spacer",
      note: "Side by side, wrapping; the Spacer pushes what follows to the end.",
      render: () => (
        <Inline gap="xs" align="baseline">
          <span className="tag">Request</span>
          <Text>Please provide monthly bank statements</Text>
          <Spacer />
          <span className="tag tag-new">New</span>
        </Inline>
      ),
    },
    {
      name: "Columns",
      note: "2:1 here; they stack when the area is narrower than 860px (try the phone width).",
      render: () => (
        <Columns layout="2:1">
          {box("Changes since the previous run")}
          {box("Key dates")}
        </Columns>
      ),
    },
    {
      name: "Grid",
      note: "As many equal columns as fit.",
      render: () => (
        <Grid min="xs">
          {box("Personas")}
          {box("Requests")}
          {box("Documents")}
          {box("Agreements")}
        </Grid>
      ),
    },
  ],
} satisfies ExampleSet;
