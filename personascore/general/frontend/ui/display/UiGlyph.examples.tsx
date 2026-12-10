/** Show how the utility glyphs read alongside labels and on a compact icon button. */
import { Button } from "@/general/frontend/ui/controls/Button";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Inline } from "@/general/frontend/ui/layout/Layout";
import { UiGlyph } from "./UiGlyph";

export default {
  component: "UiGlyph",
  group: "display",
  description: "Decorative 16px monoline glyphs for navigation, status and compact controls.",
  examples: [
    {
      name: "Navigation and utility",
      render: () => (
        <Inline gap="lg" wrap>
          <Inline gap="xs">
            <UiGlyph name="back" />
            All projects
          </Inline>
          <Inline gap="xs">
            <UiGlyph name="check" />
            Up to date
          </Inline>
          <Button icon size="sm" aria-label="Switch to dark theme">
            <UiGlyph name="moon" />
          </Button>
        </Inline>
      ),
    },
  ],
} satisfies ExampleSet;
