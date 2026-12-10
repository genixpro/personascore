import { useState } from "react";
import { Segmented, ToggleButton } from "@/general/frontend/ui/controls/ToggleButton";
import { PersonaChip } from "@/general/frontend/ui/display/Chips";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Finder, type FinderItem } from "./Finder";
import { Select } from "./fields";

const ROLES = ["Budget owner", "Evaluator", "User", "Gatekeeper"];
const TITLES = [
  "Head of Product",
  "Chief financial officer",
  "IT security manager",
  "Purchasing agent",
  "Training and development manager",
  "Computer systems analyst",
  "Compliance officer",
  "Operations lead",
  "Customer success manager",
  "Data scientist",
  "Facilities manager",
  "Legal counsel",
  "Marketing manager",
  "Network administrator",
];
const COLORS = ["coral", "teal", "butter", "lilac"] as const;

// Enough rows to need a second page, half the project's own and half shared.
const PEOPLE: FinderItem[] = TITLES.map((label, i) => ({
  value: `p${i}`,
  label,
  description: i % 2 ? "Shared persona · US mid-size employers" : "Project persona · B2B software companies",
  leading: <PersonaChip name={label.slice(0, 2).toUpperCase()} color={COLORS[i % COLORS.length]} />,
  note: ROLES[i % ROLES.length],
  keywords: i % 2 ? "shared" : "project",
  details: "Compares the options and recommends one. Researched 2026-11-02 from 14 sources.",
}));

/** A committee's members: several chosen, each with a weight, and a filter of the screen's own beside the search. */
function Members({ initial, required }: { initial: string[]; required?: boolean }) {
  const [value, setValue] = useState(initial);
  const [show, setShow] = useState("all");
  const [weights, setWeights] = useState<Record<string, number>>({});
  return (
    <Finder
      label="Members"
      description="Authoring weight sets the priority of each member’s needs when drafting a scorecard."
      selection="multiple"
      items={PEOPLE}
      value={value}
      onChange={setValue}
      chosenLabel="Chosen members"
      emptyChosen="No members yet."
      searchLabel="Add members"
      searchPlaceholder="Name, role or where they work"
      filter={(item) => show === "all" || item.keywords === show}
      onClearFilters={() => setShow("all")}
      renderFilters={(matched) => (
        <Segmented aria-label="Show" value={show} onChange={(key) => setShow(String(key ?? "all"))}>
          <ToggleButton id="all">All {matched.length}</ToggleButton>
          <ToggleButton id="project">Project {matched.filter((m) => m.keywords === "project").length}</ToggleButton>
          <ToggleButton id="shared">Shared {matched.filter((m) => m.keywords === "shared").length}</ToggleButton>
        </Segmented>
      )}
      renderChosenControl={(item) => (
        <Select
          label={`Weight of ${item.label}`}
          labelHidden
          options={[1, 2, 3].map((id) => ({ id, label: `Weight ${id}` }))}
          value={weights[item.value] ?? 2}
          onChange={(key) => setWeights({ ...weights, [item.value]: Number(key) })}
        />
      )}
      errorMessage={required && value.length === 0 ? "Choose at least one persona." : undefined}
      pageSize={5}
    />
  );
}

/** A scorecard's source: one chosen, replaced by choosing another. */
function Source() {
  const [value, setValue] = useState(["p3"]);
  return (
    <Finder
      label="Source"
      selection="single"
      items={PEOPLE}
      value={value}
      onChange={setValue}
      chosenLabel="Chosen source"
      emptyChosen="Nothing chosen yet."
      searchLabel="Find a persona"
      pageSize={5}
    />
  );
}

export default {
  component: "Finder",
  group: "forms",
  description: "Choose one or several from many: the chosen at the top, a search, filters and a page of matches.",
  examples: [
    {
      name: "Several chosen",
      note: "The chosen list keeps its rows whatever the search and the Show filter hide; each row has the screen's control.",
      render: () => <Members initial={["p0", "p3"]} />,
    },
    {
      name: "One chosen",
      note: "Rows are radios: choosing another replaces the choice, and Remove clears it.",
      render: () => <Source />,
    },
    { name: "Missing choice", render: () => <Members initial={[]} required /> },
  ],
} satisfies ExampleSet;
