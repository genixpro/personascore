import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Inline } from "@/general/frontend/ui/layout/Layout";
import { Fig, Text } from "@/general/frontend/ui/layout/Text";
import { Grade } from "./Marks";
import { Sheet, SheetBox, SheetFoot, SheetHeader, SheetRule } from "./Sheet";

export default {
  component: "Sheet",
  group: "paper",
  description:
    "A scorecard's sheet of card stock: header block, headline box, rules and sign-off. Off-white by day, charcoal by night.",
  examples: [
    {
      name: "Sheet",
      note: "The header block with its headline box, a double rule closing a block, and the sign-off at the foot.",
      render: () => (
        <Sheet aria-label="Review scorecard">
          <SheetHeader
            title="Review scorecard"
            meta="acme.example · Desktop screen · 7 Mar 2026 · Judged by 3 personas"
            aside={
              <SheetBox label="Panel score">
                <Inline gap="sm" align="baseline">
                  <Fig size="2xl" weight="semibold">
                    74
                  </Fig>
                  <Grade letter="C" circled size="lg" />
                </Inline>
                <Text size="sm">range 69–78</Text>
              </SheetBox>
            }
          />
          <Text as="p">The form’s body: a rubric, the reviewers’ notes.</Text>
          <SheetRule double />
          <SheetFoot>
            <span>Scored by Persona Score</span>
            <span>7 Mar 2026</span>
          </SheetFoot>
        </Sheet>
      ),
    },
  ],
} satisfies ExampleSet;
