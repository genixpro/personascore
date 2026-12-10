import { useState } from "react";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { type CollectionView, ViewSwitch } from "@/general/frontend/ui/controls/ViewSwitch";
import { Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "./ScreenHeader";

/** A working view switch, so the example's header can be tried as it is on Personas. */
function Switch() {
  const [view, setView] = useState<CollectionView>("grid");
  return <ViewSwitch view={view} onChange={setView} />;
}

export default {
  component: "ScreenHeader",
  group: "screen",
  description:
    "The top of every screen: the trail back, its name, its plain explanation, and actions in one order: view, secondaries, primary.",
  examples: [
    {
      name: "A list screen",
      render: () => (
        <ScreenHeader
          title="Personas"
          explain="The people your product is for, each researched from cited sources."
          view={<Switch />}
          secondary={<Button>New committee</Button>}
          primary={<Button variant="pri">Add persona</Button>}
        />
      ),
    },
    {
      name: "One item's page",
      render: () => (
        <ScreenHeader
          trail={[{ label: "Scoring", href: "#" }]}
          label="Scorecard"
          title="Homepage first impression"
          secondary={
            <>
              <Button>Rename scorecard</Button>
              <Link button="sec" href="#">
                Regenerate scorecard
              </Link>
            </>
          }
          primary={<Button variant="pri">Score a page</Button>}
        >
          <Text tone="muted">Version 3</Text>
        </ScreenHeader>
      ),
    },
    {
      name: "Two screens deep",
      render: () => (
        <ScreenHeader
          trail={[
            { label: "Scoring", href: "#scoring" },
            { label: "Homepage first impression", href: "#scorecard" },
          ]}
          label="Scoring run"
          title="acme.com/pricing"
          secondary={<Button>Print scorecard</Button>}
        />
      ),
    },
  ],
} satisfies ExampleSet;
