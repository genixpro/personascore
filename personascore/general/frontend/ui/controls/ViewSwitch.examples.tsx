import { useState } from "react";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { type CollectionView, ViewSwitch } from "./ViewSwitch";

function Switch({ initial }: { initial: CollectionView }) {
  const [view, setView] = useState<CollectionView>(initial);
  return <ViewSwitch view={view} onChange={setView} />;
}

export default {
  component: "ViewSwitch",
  group: "controls",
  description: "Grid or list for a screen of cards; useStoredView remembers the choice per screen.",
  examples: [
    { name: "Grid", note: "The default.", render: () => <Switch initial="grid" /> },
    { name: "List", note: "Compact rows for scanning many.", render: () => <Switch initial="list" /> },
  ],
} satisfies ExampleSet;
