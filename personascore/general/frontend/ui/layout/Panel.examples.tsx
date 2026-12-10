import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Inline, Spacer, Stack } from "./Layout";
import { Panel, Rows } from "./Panel";
import { Heading, Text } from "./Text";

export default {
  component: "Panel, Rows",
  group: "layout",
  description:
    "Panel is a card: every group of content on a page sits in one, and cards do not nest. Featured lifts the one surface a view leads with. Rows separates list items with hairlines.",
  examples: [
    {
      name: "Panel score",
      render: () => (
        <Panel featured padding="lg">
          <span className="fig">74</span> out of 100
        </Panel>
      ),
    },
    {
      name: "Unavailable result",
      render: () => (
        <Panel featured padding="lg">
          No panel score available.
        </Panel>
      ),
    },
    {
      name: "Panels",
      render: () => (
        <Stack gap="md">
          <Panel>
            <Text>A card: white, a quiet edge and a soft shadow, with medium padding.</Text>
          </Panel>
          <Panel padding="lg">
            <Heading level={3} size="lg">
              A page&apos;s main card
            </Heading>
          </Panel>
          <Panel padding="sm">
            <Text size="sm">A compact card.</Text>
          </Panel>
        </Stack>
      ),
    },
    {
      name: "Rows",
      render: () => (
        <Rows ruledTop>
          {[
            ["Head of Growth", "Buyer"],
            ["Data analyst", "User"],
            ["Founder", "Champion"],
          ].map(([persona, role]) => (
            <Inline as="li" key={persona} gap="sm" align="baseline">
              <Text weight="medium">{persona}</Text>
              <Spacer />
              <Text tone="muted" size="sm">
                {role}
              </Text>
            </Inline>
          ))}
        </Rows>
      ),
    },
  ],
} satisfies ExampleSet;
