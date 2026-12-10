import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Text } from "@/general/frontend/ui/layout/Text";
import { PageOutline } from "./PageOutline";

const ITEMS = [
  { id: "outline-example-pains", label: "Pains", count: 4 },
  { id: "outline-example-triggers", label: "Triggers", count: 2 },
  { id: "outline-example-objections", label: "Objections", count: 0 },
];

/** The outline beside the sections it points at, as a long persona page lays them out. */
function ResearchOutline() {
  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(10rem, 14rem) 1fr", gap: "2rem" }}>
      <PageOutline label="Research" items={ITEMS} />
      <div>
        {ITEMS.map((item) => (
          <section key={item.id} id={item.id} style={{ minHeight: "8rem" }}>
            <Text weight="semibold">{item.label}</Text>
          </section>
        ))}
      </div>
    </div>
  );
}

export default {
  component: "PageOutline",
  group: "screen",
  description: "Jump links to a long page's sections, with counts, marking the one in view; chips on a phone.",
  examples: [{ name: "Research sections", render: () => <ResearchOutline /> }],
} satisfies ExampleSet;
