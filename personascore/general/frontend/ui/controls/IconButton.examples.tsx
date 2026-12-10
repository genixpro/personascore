import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Inline } from "@/general/frontend/ui/layout/Layout";
import { Text } from "@/general/frontend/ui/layout/Text";
import { IconButton, IconLink } from "./IconButton";

export default {
  component: "IconButton",
  group: "controls",
  description:
    "A control drawn as a glyph alone, for an action people already know by its picture. Its label names it for " +
    "assistive technology and is its tooltip.",
  examples: [
    {
      name: "Actions on a row",
      note: "Hover or focus one to read what it does.",
      render: () => (
        <Inline gap="xs">
          <Text weight="semibold">Dana the Store owner</Text>
          <IconLink glyph="edit" label="Edit Dana the Store owner" href="/__ui" />
          <IconButton glyph="trash" label="Remove Dana the Store owner" />
          <IconButton glyph="close" label="Take Dana the Store owner off the list" />
        </Inline>
      ),
    },
    {
      name: "Framed",
      note: "Beside framed buttons, such as a screen header's actions or a wizard's Back.",
      render: () => (
        <Inline gap="xs">
          <IconLink framed glyph="back" label="Back" href="/__ui" />
          <IconLink framed glyph="share" label="Share" href="/__ui" />
        </Inline>
      ),
    },
    {
      name: "Disabled",
      render: () => <IconButton glyph="trash" label="Remove Dana the Store owner" isDisabled />,
    },
  ],
} satisfies ExampleSet;
