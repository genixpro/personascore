import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Inline } from "@/general/frontend/ui/layout/Layout";
import { Button } from "./Button";

export default {
  component: "Button",
  group: "controls",
  description: "Every button in the app. Primary is the one main action on a screen.",
  examples: [
    {
      name: "Variants",
      note: "One primary per screen; secondary for everything else; quiet for a third action; link where a button sits in text.",
      render: () => (
        <Inline gap="sm">
          <Button variant="pri">Start research</Button>
          <Button>Copy as text</Button>
          <Button variant="quiet">New scorecard</Button>
          <Button variant="link">View sources</Button>
        </Inline>
      ),
    },
    {
      name: "Danger",
      note: "Only as the confirm of an irreversible action, inside its ConfirmDialog; never a red fill.",
      render: () => (
        <Inline gap="sm">
          <Button>Cancel</Button>
          <Button variant="danger">Delete project</Button>
        </Inline>
      ),
    },
    {
      name: "Small and icon",
      render: () => (
        <Inline gap="sm">
          <Button size="sm">Previous</Button>
          <Button size="sm">Next</Button>
          <Button size="sm" icon aria-label="Zoom out">
            −
          </Button>
          <Button size="sm" icon aria-label="Zoom in">
            +
          </Button>
        </Inline>
      ),
    },
    {
      name: "Disabled and pending",
      note: "Pending keeps the button's width and tells screen readers the action is running.",
      render: () => (
        <Inline gap="sm">
          <Button variant="pri" isDisabled>
            Start research
          </Button>
          <Button variant="pri" isPending>
            Starting…
          </Button>
          <Button isDisabled>Next</Button>
        </Inline>
      ),
    },
  ],
} satisfies ExampleSet;
