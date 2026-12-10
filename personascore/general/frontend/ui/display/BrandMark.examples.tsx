/** Show the logo at the sizes the app uses: the sidebar and top bar, and the sign-in page. */
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Inline } from "@/general/frontend/ui/layout/Layout";
import { BrandMark } from "./BrandMark";

export default {
  component: "BrandMark",
  group: "display",
  description: "The official winking dial logo, in the theme's brand colours.",
  examples: [
    {
      name: "Navigation and sign-in sizes",
      render: () => (
        <Inline gap="lg">
          <BrandMark height={32} />
          <BrandMark height={48} />
        </Inline>
      ),
    },
  ],
} satisfies ExampleSet;
