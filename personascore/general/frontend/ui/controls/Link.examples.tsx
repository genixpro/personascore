import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Grid, Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Fig, Text } from "@/general/frontend/ui/layout/Text";
import { Link, NavItem } from "./Link";

export default {
  component: "Link",
  group: "controls",
  description: "Every link in the app. In-app paths route without reloading the page.",
  examples: [
    {
      name: "As the name of a row",
      note: "No underline at rest; the coral one comes under the pointer and on keyboard focus.",
      render: () => (
        <Link href="/__ui">
          <Text weight="semibold">Dana the Store owner</Text>
        </Link>
      ),
    },
    {
      name: "With a glyph",
      note: "A link that is not a name carries a glyph: before the words for what it does, after them for where it goes.",
      render: () => (
        <Inline gap="lg">
          <Link href="/__ui" icon="back">
            All personas
          </Link>
          <Link href="/__ui" icon="plus">
            Add a persona
          </Link>
          <Link href="/__ui" iconEnd="forward">
            See all 12 pains
          </Link>
          <Link href="/__ui" iconEnd="external" target="_blank">
            acme.example
          </Link>
        </Inline>
      ),
    },
    {
      name: "As a button",
      note: "For a link that is the action of an empty state or a panel.",
      render: () => (
        <Inline gap="sm">
          <Link href="/__ui" button="pri">
            Go to projects
          </Link>
          <Link href="/__ui" button="sec" size="sm">
            Go to files and runs
          </Link>
        </Inline>
      ),
    },
    {
      name: "Tile",
      note: "A whole card that opens a screen, such as a count on Overview.",
      render: () => (
        <Grid as="ul" min="xs">
          <li>
            <Link href="/__ui" look="tile">
              <Fig size="xl" weight="medium">
                5
              </Fig>
              <span>Personas</span>
              <Text tone="muted">2 high</Text>
            </Link>
          </li>
          <li>
            <Link href="/__ui" look="tile">
              <Fig size="xl" weight="medium">
                18
              </Fig>
              <span>Documents</span>
            </Link>
          </li>
        </Grid>
      ),
    },
    {
      name: "Navigation item",
      note: 'Marks itself aria-current="page" on its page; the sidebar styles that.',
      render: () => (
        <Stack as="nav" gap="2xs" aria-label="Example">
          <NavItem href="/__ui" className="side-link">
            The gallery (current)
          </NavItem>
          <NavItem href="/" end className="side-link">
            Projects
          </NavItem>
        </Stack>
      ),
    },
  ],
} satisfies ExampleSet;
