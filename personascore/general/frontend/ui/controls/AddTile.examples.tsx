import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Item, ItemList } from "@/general/frontend/ui/collections/ItemList";
import { Avatar } from "@/general/frontend/ui/display/Avatar";
import { Grid, Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel, Rows } from "@/general/frontend/ui/layout/Panel";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { AddTile } from "./AddTile";

const CARDS = ["Pricing page clarity", "Buying committee"];

export default {
  component: "AddTile",
  group: "controls",
  description: "The dashed first item of a grid or list, which opens the flow that adds to the collection.",
  examples: [
    {
      name: "Grid",
      note: "Leads the cards and takes their height.",
      render: () => (
        <Grid as="ul" min="xs" aria-label="Scorecards">
          <AddTile view="grid" href="#new">
            New scorecard
          </AddTile>
          {CARDS.map((name) => (
            <Panel key={name} as="li" lift>
              <Stack gap="xs">
                <Heading level={3} size="md">
                  {name}
                </Heading>
                <Text size="sm" tone="muted">
                  5 questions · version 1
                </Text>
              </Stack>
            </Panel>
          ))}
        </Grid>
      ),
    },
    {
      name: "List",
      note: "The first row of the list's card.",
      render: () => (
        <Panel padding="none">
          <Rows as="ul" aria-label="Scorecards">
            <AddTile view="list" href="#new">
              New scorecard
            </AddTile>
            {CARDS.map((name) => (
              <li key={name}>
                <Text weight="semibold">{name}</Text>
              </li>
            ))}
          </Rows>
        </Panel>
      ),
    },
    {
      name: "In an ItemList",
      note: "A button rather than a link, for adding in a dialog.",
      render: () => (
        <ItemList aria-label="Team">
          <AddTile view="list" onPress={() => {}}>
            Invite a teammate
          </AddTile>
          <Item lead={<Avatar name="Ada" />} title="Ada" meta="ada@example.com" />
        </ItemList>
      ),
    },
    {
      name: "Stack",
      note: "A bar over full-width cards.",
      render: () => (
        <Stack as="ul" gap="sm" aria-label="Judges">
          <AddTile view="stack" href="#new">
            Build a Judge
          </AddTile>
          <Panel as="li">
            <Text weight="semibold">Standard</Text>
          </Panel>
        </Stack>
      ),
    },
  ],
} satisfies ExampleSet;
