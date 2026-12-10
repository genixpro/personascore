import { useState } from "react";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import { NestedChoices, type NestedRow } from "./NestedChoices";

// Three kinds of scoring, one with a coming-soon part, as the gallery shows the rows in each state.
const ROWS: NestedRow[] = [
  {
    value: "website",
    title: "Website scoring",
    description: "Each persona grades the pages a visitor lands on",
    icon: <UiGlyph name="search" />,
    parts: [
      { value: "website_home", title: "Home page", description: "The first screen and what it promises" },
      { value: "website_pricing", title: "Pricing page", description: "Plans, limits and what they cost" },
      // A part that cannot be chosen yet: listed, disabled, with its tag.
      {
        value: "website_signup",
        title: "Sign-up journey",
        description: "From the first click to a working account",
        available: false,
        tag: "Coming soon",
      },
    ],
  },
  {
    // Off in the first example, so it shows closed.
    value: "competitors",
    title: "Competitor comparison",
    description: "The same personas grade the alternatives",
    icon: <UiGlyph name="chart" />,
    parts: [
      { value: "competitors_home", title: "Home pages", description: "Side by side with yours" },
      { value: "competitors_pricing", title: "Pricing pages", available: false, tag: "Coming soon" },
    ],
  },
  {
    // Fully on: a tick and "2 of 2".
    value: "copy",
    title: "Copy critique",
    description: "Headlines and calls to action, line by line",
    icon: <UiGlyph name="document" />,
    parts: [
      { value: "copy_headlines", title: "Headlines", description: "What each persona takes them to mean" },
      { value: "copy_actions", title: "Calls to action", description: "Whether the next step is clear" },
    ],
  },
];

/** The rows over local state, with the error shown while nothing is chosen, as a form would use them. */
function Scope({ initial }: { initial: string[] }) {
  const [value, setValue] = useState(initial);
  return (
    <NestedChoices
      label="What to score"
      description="Tick a row to open its parts."
      rows={ROWS}
      value={value}
      onChange={setValue}
      errorMessage={value.length ? undefined : "Choose at least one part."}
    />
  );
}

export default {
  component: "NestedChoices",
  group: "forms",
  description: "Stacked rows that open a checklist of their parts while on.",
  examples: [
    {
      name: "Some on, one partly",
      note: "Website scoring is partly on (a dash and a count), copy critique fully, competitors off and closed.",
      render: () => <Scope initial={["website_home", "copy_headlines", "copy_actions"]} />,
    },
    { name: "None on", note: "The error says what is needed.", render: () => <Scope initial={[]} /> },
  ],
} satisfies ExampleSet;
