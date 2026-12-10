import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Stack } from "./Layout";
import { Count, Fact, Facts, Fig, Heading, Text } from "./Text";

export default {
  component: "Heading, Text, Fig, Facts",
  group: "layout",
  description: "Type on the scale (12, 14, 16, 20, 28, 40). Words in DM Sans, figures in IBM Plex Mono.",
  examples: [
    {
      name: "Headings",
      note: "The level is the outline; the size is the look.",
      render: () => (
        <Stack gap="sm">
          <Heading level={2} size="2xl">
            Every claim, sourced.
          </Heading>
          <Heading level={2} size="xl">
            Acme launch
          </Heading>
          <Heading level={3} size="lg" ruled>
            Changed since the previous run
          </Heading>
          <Heading level={4} size="md">
            Mentions
            <Count n={15} />
          </Heading>
        </Stack>
      ),
    },
    {
      name: "Text tones and sizes",
      render: () => (
        <Stack gap="2xs">
          <Text size="md">Body at 16px.</Text>
          <Text>Body at 14px, the default.</Text>
          <Text tone="muted">Muted: secondary lines.</Text>
          <Text tone="faint" size="xs">
            Faint at 12px: captions and sources.
          </Text>
          <Text weight="semibold">Semibold for names.</Text>
        </Stack>
      ),
    },
    {
      name: "Figures",
      render: () => (
        <Stack gap="2xs">
          <Fig size="xl">$4,812,340</Fig>
          <Fig size="lg">61.4%</Fig>
          <Fig>1,278</Fig>
        </Stack>
      ),
    },
    {
      name: "Facts",
      render: () => (
        <Facts layout="side">
          <Fact label="Created">30 Jun 2027</Fact>
          <Fact label="Product">Acme Analytics</Fact>
        </Facts>
      ),
    },
  ],
} satisfies ExampleSet;
