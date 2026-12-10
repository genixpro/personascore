import { useState } from "react";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { PersonaChip } from "@/general/frontend/ui/display/Chips";
import { ChoiceList, type ChoiceRow } from "./ChoiceList";

// The research sections the wizard's fourth step offers; the role is always researched.
const ROWS: ChoiceRow[] = [
  {
    value: "role",
    label: "Their role",
    description: "What they do and answer for",
    locked: "Always included: every persona needs it.",
  },
  { value: "goals", label: "Goals", description: "What they are trying to get done" },
  { value: "objections", label: "Objections", description: "What would stop them buying" },
  { value: "channels", label: "Where they look", description: "The places they hear about products like yours" },
];

// Rows that lead with a chip identifying each one: the chip is drawn inside the click target but is not the name.
const LED: ChoiceRow[] = [
  {
    value: "p1",
    label: "Decision maker",
    description: "Owns the budget",
    leading: <PersonaChip name="Head of Product" color="coral" />,
  },
  {
    value: "p2",
    label: "Gatekeeper",
    description: "Signs off the spend",
    leading: <PersonaChip name="Finance" color="teal" />,
  },
];

/** Rows with leading chips over local state. */
function Led() {
  const [value, setValue] = useState(["p1"]);
  return <ChoiceList label="Personas to score with" rows={LED} value={value} onChange={setValue} />;
}

/** The list over local state, with the error shown while only the locked row is chosen. */
function Sections({ initial, required }: { initial: string[]; required?: boolean }) {
  const [value, setValue] = useState(initial);
  const extra = value.filter((v) => v !== "role").length;
  return (
    <ChoiceList
      label="What to research"
      description="Each section is one round of research."
      rows={ROWS}
      value={value}
      onChange={setValue}
      errorMessage={required && extra === 0 ? "Choose at least one more section." : undefined}
    />
  );
}

export default {
  component: "ChoiceList",
  group: "forms",
  description: "A checklist with a line per row; a locked row stays chosen and says why.",
  examples: [
    {
      name: "Some chosen, one locked",
      note: "The role is locked on; it is part of the value whether or not the caller passes it.",
      render: () => <Sections initial={["role", "goals"]} />,
    },
    { name: "Missing choice", render: () => <Sections initial={[]} required /> },
    {
      name: "With leading content",
      note: "A chip before each label, inside the row's click target; the row is still named by its label.",
      render: () => <Led />,
    },
  ],
} satisfies ExampleSet;
