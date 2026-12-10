import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Section } from "./Section";
import { Text } from "./Text";

export default {
  component: "Section",
  group: "layout",
  description: "A titled region of a page: heading with count and actions, a note, then its content.",
  examples: [
    {
      name: "Ruled, with a count and an action",
      render: () => (
        <Section title="Open points" count={3} ruled actions={<Button size="sm">Copy as text</Button>}>
          <Text tone="muted">Questions the research could not settle from its sources.</Text>
        </Section>
      ),
    },
    {
      name: "With a note",
      render: () => (
        <Section title="Evidence" level={3} count={13} note="Every claim is shown with its source.">
          <Text>…</Text>
        </Section>
      ),
    },
    {
      name: "In a card",
      note: 'The usual section: its heading on the page, its content on a card. Use card="flush" for rows.',
      render: () => (
        <Section title="Workspace name" card>
          <Text>Acme Analytics</Text>
        </Section>
      ),
    },
  ],
} satisfies ExampleSet;
