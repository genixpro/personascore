import { useState } from "react";
import type { Key } from "react-aria-components";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Checkbox, Form, SearchField, Select, TextArea, TextField } from "./fields";

// A filter's choices; the empty id is "no filter", as a screen's filter uses it.
const TYPES = [
  { id: "", label: "All types" },
  { id: "buyer", label: "Buyer" },
  { id: "user", label: "User" },
  { id: "champion", label: "Champion" },
  // Longer than a phone is wide: the field keeps its width and cuts the choice with an ellipsis.
  { id: "long", label: "Champion inside a procurement committee at a regulated enterprise · since 2024" },
];

/** A controlled Select, so the gallery shows the chosen option sticking as the screens use it. */
function TypeSelect() {
  const [value, setValue] = useState<Key>("");
  return <Select label="Type" options={TYPES} value={value} onChange={setValue} />;
}

/** A controlled SearchField, prefilled so the clear button and Escape-to-clear have something to clear. */
function Search() {
  const [q, setQ] = useState("Acme");
  return <SearchField label="Search personas" value={q} onChange={setQ} placeholder="Search by name" />;
}

// One example per field kind, then the fields together in a Form, where required-field validation shows.
export default {
  component: "Form fields",
  group: "forms",
  description: "TextField, TextArea, SearchField, Select and Checkbox: labelled, with their errors shown beside them.",
  examples: [
    {
      name: "Text",
      render: () => (
        <Stack gap="md">
          <TextField label="Project name" placeholder="Acme launch" description="As your team calls it." />
          <TextField label="Product URL" isRequired isInvalid defaultValue="" description="Required." />
          <TextField label="Read only" defaultValue="Acme Analytics, Inc." isReadOnly />
          <TextField label="Disabled" isDisabled defaultValue="Not editable" />
        </Stack>
      ),
    },
    {
      name: "Text area",
      note: "For a few sentences. Enter starts a new line; the box can be dragged taller.",
      render: () => (
        <TextArea
          label="Brief"
          description="Optional. What the product does and who it is for."
          placeholder="Analytics for small online shops…"
        />
      ),
    },
    { name: "Search", note: "Escape clears it.", render: () => <Search /> },
    { name: "Select", note: "Type a letter to jump to an option.", render: () => <TypeSelect /> },
    {
      name: "Checkbox",
      render: () => (
        <Stack gap="xs">
          <Checkbox defaultSelected>Well evidenced</Checkbox>
          <Checkbox>Changed since written</Checkbox>
          <Checkbox isDisabled>Unavailable</Checkbox>
        </Stack>
      ),
    },
    {
      name: "Checkbox with a line",
      note: "Named by its label, described by the line under it.",
      render: () => <Checkbox description="Only statements tied to a page">Well evidenced</Checkbox>,
    },
    {
      name: "In a form",
      note: "Submitting with a required field empty shows the message beside it.",
      render: () => (
        <Form onSubmit={(e) => e.preventDefault()}>
          <TextField label="Project name" isRequired />
          <Button type="submit" variant="pri">
            Create project
          </Button>
        </Form>
      ),
    },
  ],
} satisfies ExampleSet;
