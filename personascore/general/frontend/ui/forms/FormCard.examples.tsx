import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Checkbox, TextField } from "./fields";
import { FormActions, FormCard } from "./FormCard";

export default {
  component: "FormCard",
  group: "forms",
  description: "A form that is a screen's content: a card, fields at the form measure, actions in a footer row.",
  examples: [
    {
      name: "Under a section heading",
      note: "The heading names the form; the submit is the screen's primary action when the form is its purpose.",
      render: () => (
        <Section title="Create a key">
          <FormCard
            aria-label="Create a key"
            actions={
              <>
                <Button type="submit" variant="pri">
                  Create key
                </Button>
                <Button variant="quiet">Cancel</Button>
              </>
            }
          >
            <TextField label="Integration name" />
            <Checkbox>Read project data and results</Checkbox>
            <Checkbox>Change project data and personas</Checkbox>
            <TextField label="Expires in days" defaultValue="90" />
          </FormCard>
        </Section>
      ),
    },
    {
      name: "A form across several cards",
      note: "FormActions sits on the page under the last card. Prefer one FormCard when the form fits in it.",
      render: () => (
        <Stack gap="lg">
          <Panel>
            <TextField label="Name" defaultValue="Product buying committee" />
          </Panel>
          <Panel>
            <Checkbox>Head of product</Checkbox>
          </Panel>
          <FormActions>
            <Button variant="pri">Save changes</Button>
            <Button>Cancel</Button>
          </FormActions>
        </Stack>
      ),
    },
  ],
} satisfies ExampleSet;
