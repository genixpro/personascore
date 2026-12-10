import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Page } from "./Page";
import { Panel } from "./Panel";
import { Text } from "./Text";

export default {
  component: "Page",
  group: "layout",
  description: "A screen's content area: a fixed left gutter, the full width, its blocks a section apart.",
  examples: [
    {
      name: "Full width",
      render: () => (
        <Page>
          <Panel>
            <Text>Blocks sit a section’s space apart.</Text>
          </Panel>
          <Panel>
            <Text>It fills the width; text caps its own line length.</Text>
          </Panel>
        </Page>
      ),
    },
  ],
} satisfies ExampleSet;
