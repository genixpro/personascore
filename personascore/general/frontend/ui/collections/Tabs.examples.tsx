import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Text } from "@/general/frontend/ui/layout/Text";
import { Tab, TabList, TabPanel, Tabs } from "./Tabs";

export default {
  component: "Tabs",
  group: "collections",
  description: "Views of one thing, one at a time. A Tab with an href is a page of its own.",
  examples: [
    {
      name: "Views",
      render: () => (
        <Tabs>
          <TabList aria-label="How documents are listed">
            <Tab id="tree">By category</Tab>
            <Tab id="files">By file</Tab>
            <Tab id="map" isDisabled>
              Map
            </Tab>
          </TabList>
          <TabPanel id="tree">
            <Text tone="muted">The category tree.</Text>
          </TabPanel>
          <TabPanel id="files">
            <Text tone="muted">The list of files.</Text>
          </TabPanel>
          <TabPanel id="map">
            <Text tone="muted">The map.</Text>
          </TabPanel>
        </Tabs>
      ),
    },
  ],
} satisfies ExampleSet;
