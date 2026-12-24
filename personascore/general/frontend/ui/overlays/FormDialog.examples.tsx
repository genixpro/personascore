import { useState } from "react";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Button } from "@/general/frontend/ui/controls/Button";
import { TextField } from "@/general/frontend/ui/forms/fields";
import { FormDialog } from "./FormDialog";

/** A button that opens the form; submitting closes it, or shows a refusal. */
function Rename({ error }: { error?: Error }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("Acme");
  return (
    <>
      <Button size="sm" onPress={() => setOpen(true)}>
        Rename
      </Button>
      {open && (
        <FormDialog
          title="Rename workspace"
          submitLabel="Save name"
          onClose={() => setOpen(false)}
          onSubmit={() => setOpen(false)}
          error={error}
        >
          <TextField label="Workspace name" value={name} onChange={setName} isRequired autoFocus />
        </FormDialog>
      )}
    </>
  );
}

export default {
  component: "FormDialog",
  group: "overlays",
  description: "A short form over the screen, for adding to a list or changing one thing.",
  examples: [
    { name: "One field", note: "Enter submits; Escape or Cancel closes it.", render: () => <Rename /> },
    {
      name: "Refused",
      note: "The reason shows above the buttons and what was typed stays.",
      render: () => <Rename error={new Error("That name is already in use.")} />,
    },
  ],
} satisfies ExampleSet;
