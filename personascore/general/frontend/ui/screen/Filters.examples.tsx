import { useState } from "react";
import type { Key } from "react-aria-components";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Segmented, ToggleButton } from "@/general/frontend/ui/controls/ToggleButton";
import { SearchField } from "@/general/frontend/ui/forms/fields";
import { Filters } from "./Filters";

export default {
  component: "Filters",
  group: "screen",
  description: "The one filter row a screen may put on the page, directly above the cards it filters.",
  examples: [
    {
      name: "Search and a segmented choice",
      render: () => <SearchAndShow />,
    },
  ],
} satisfies ExampleSet;

/** A filter row with its own state, as a screen would hold it. */
function SearchAndShow() {
  const [show, setShow] = useState<Key | null>("all");
  return (
    <Filters aria-label="Filter personas">
      <SearchField label="Search" placeholder="Name or role" />
      <Segmented aria-label="Show" value={show} onChange={setShow}>
        <ToggleButton id="all">All</ToggleButton>
        <ToggleButton id="shared">Shared</ToggleButton>
      </Segmented>
    </Filters>
  );
}
