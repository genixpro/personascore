import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Text } from "@/general/frontend/ui/layout/Text";
import { Disclosure } from "./Disclosure";

export default {
  component: "Disclosure",
  group: "collections",
  description: "A section that opens and closes; its trigger announces whether it is open.",
  examples: [
    {
      name: "Section and link looks",
      render: () => (
        <Stack gap="md">
          <Disclosure title="List of documents" defaultExpanded>
            <Text tone="muted">18 documents in 6 categories.</Text>
          </Disclosure>
          <Disclosure title="SQL" look="link">
            <pre className="ln-sql">
              <code>select sum(amount) from ledger</code>
            </pre>
          </Disclosure>
        </Stack>
      ),
    },
  ],
} satisfies ExampleSet;
