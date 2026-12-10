import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Grade, MarginNote, Stamp } from "./Marks";
import { Sheet } from "./Sheet";

export default {
  component: "Marks",
  group: "paper",
  description: "The reviewer's red-pen marks: grades, stamps and margin notes. Words first, never colour alone.",
  examples: [
    {
      name: "Grades and stamps",
      note: "The caller decides the letter. Circle a headline grade; stamp a verdict.",
      render: () => (
        <Sheet as="div">
          <Inline gap="lg" align="center">
            <Grade letter="B+" size="sm" />
            <Grade letter="C" />
            <Grade letter="F" circled />
            <Grade letter="A" circled size="lg" />
            <Stamp tone="blocker">Blocker</Stamp>
            <Stamp tone="clear">Clears the threshold</Stamp>
          </Inline>
        </Sheet>
      ),
    },
    {
      name: "Margin notes",
      note: "What the reviewer saw in ink; what they ask to change in red pen.",
      render: () => (
        <Sheet as="div">
          <Stack gap="sm">
            <MarginNote label="Evidence">I could not find any price at all without contacting sales.</MarginNote>
            <MarginNote label="To improve" tone="pen" glyph="improve">
              Publish a price for small shops.
            </MarginNote>
          </Stack>
        </Sheet>
      ),
    },
  ],
} satisfies ExampleSet;
