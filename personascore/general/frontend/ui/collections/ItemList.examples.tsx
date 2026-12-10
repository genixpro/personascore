import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Button } from "@/general/frontend/ui/controls/Button";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Item, ItemList } from "./ItemList";

export default {
  component: "ItemList",
  group: "collections",
  description: "The things a workspace manages, one row each in a card: title and status, details, then actions.",
  examples: [
    {
      name: "Keys with status and actions",
      note: "Two actions at most in a row; a destructive one opens a ConfirmDialog with the danger button.",
      render: () => (
        <Section title="Workspace keys" count={2}>
          <ItemList aria-label="Workspace keys">
            <Item
              title="CI pipeline"
              status={<StatusMark tone="holds">Active</StatusMark>}
              meta="Acme Analytics · Read, change · Expires 9 Mar 2027 · Last used today"
              actions={
                <>
                  <Button size="sm">Issue replacement</Button>
                  <Button size="sm" variant="quiet">
                    Revoke
                  </Button>
                </>
              }
            />
            <Item
              title="Old Zapier key"
              status={<StatusMark tone="neutral">Revoked</StatusMark>}
              meta="All projects · Read · Revoked by Ada on 2 Dec 2026"
            />
          </ItemList>
        </Section>
      ),
    },
  ],
} satisfies ExampleSet;
