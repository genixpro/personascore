import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { SectionNav } from "./SectionNav";

export default {
  component: "SectionNav",
  group: "screen",
  description: "A screen's sections as links styled as tabs, one page each.",
  examples: [
    {
      name: "A persona's sections",
      render: () => (
        <SectionNav
          screen="Persona"
          sections={[
            // The gallery's own address, so the first link shows as the current section.
            { href: "/__ui", label: "Role" },
            { href: "/__ui/pains", label: "Pain points" },
            { href: "/__ui/sources", label: "Sources" },
          ]}
        />
      ),
    },
  ],
} satisfies ExampleSet;
