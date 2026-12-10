import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Fig } from "@/general/frontend/ui/layout/Text";
import { Button } from "./Button";
import { Toolbar } from "./Toolbar";

export default {
  component: "Toolbar",
  group: "controls",
  description: "A row of controls that is one tab stop; arrow keys move between them.",
  examples: [
    {
      name: "Page controls",
      render: () => (
        <Toolbar aria-label="Page controls">
          <Button size="sm" isDisabled>
            Previous
          </Button>
          <span className="viewer-pos">
            Page <Fig>1</Fig> of <Fig>8</Fig>
          </span>
          <Button size="sm">Next</Button>
          <span className="viewer-bar-gap" />
          <Button size="sm" icon aria-label="Zoom out">
            −
          </Button>
          <Fig>100%</Fig>
          <Button size="sm" icon aria-label="Zoom in">
            +
          </Button>
        </Toolbar>
      ),
    },
  ],
} satisfies ExampleSet;
