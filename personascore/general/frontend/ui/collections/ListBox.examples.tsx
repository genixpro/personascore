import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Text } from "@/general/frontend/ui/layout/Text";
import { ListBox, ListBoxItem } from "./ListBox";

export default {
  component: "ListBox",
  group: "collections",
  description: "A list to pick from: one tab stop, arrow keys, type-ahead.",
  examples: [
    {
      name: "Single selection",
      render: () => (
        <ListBox aria-label="Personas" selectionMode="single" defaultSelectedKeys={["b"]}>
          <ListBoxItem id="a" textValue="Head of Growth">
            <Text weight="semibold">Head of Growth</Text>
            <Text size="xs" tone="muted">
              Buyer · 12 sources
            </Text>
          </ListBoxItem>
          <ListBoxItem id="b" textValue="Founding engineer">
            <Text weight="semibold">Founding engineer</Text>
            <Text size="xs" tone="muted">
              User · 8 sources
            </Text>
          </ListBoxItem>
          <ListBoxItem id="c" textValue="Finance lead" isDisabled>
            <Text weight="semibold">Finance lead</Text>
            <Text size="xs" tone="muted">
              Not researched yet (disabled)
            </Text>
          </ListBoxItem>
        </ListBox>
      ),
    },
  ],
} satisfies ExampleSet;
