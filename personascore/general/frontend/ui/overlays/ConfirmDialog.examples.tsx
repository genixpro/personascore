import { useState } from "react";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Select } from "@/general/frontend/ui/forms/fields";
import { Text } from "@/general/frontend/ui/layout/Text";
import { ConfirmDialog } from "./ConfirmDialog";

/** A button that opens the dialog; confirming just closes it again. */
function Ask({ open: initiallyOpen = false }: { open?: boolean }) {
  const [open, setOpen] = useState(initiallyOpen);
  return (
    <>
      <Button size="sm" onPress={() => setOpen(true)}>
        Delete project
      </Button>
      <ConfirmDialog
        isOpen={open}
        onOpenChange={setOpen}
        title="Delete Acme launch?"
        confirmLabel="Delete project"
        onConfirm={() => setOpen(false)}
      >
        <Text as="p">Its personas, research and scores are deleted for good. This cannot be undone.</Text>
      </ConfirmDialog>
    </>
  );
}

/** A routine choice uses the standard dialog role and primary action. */
function ChooseProject() {
  const [open, setOpen] = useState(false);
  const [project, setProject] = useState<string | null>(null);
  return (
    <>
      <Button size="sm" onPress={() => setOpen(true)}>
        Choose project
      </Button>
      <ConfirmDialog
        isOpen={open}
        onOpenChange={setOpen}
        title="Choose a project"
        variant="pri"
        confirmLabel="Continue"
        isConfirmDisabled={!project}
        onConfirm={() => setOpen(false)}
      >
        <Select
          label="Destination project"
          value={project}
          onChange={(value) => setProject(String(value))}
          options={[
            { id: "acme", label: "Acme launch" },
            { id: "retail", label: "Retail research" },
          ]}
        />
      </ConfirmDialog>
    </>
  );
}

export default {
  component: "ConfirmDialog",
  group: "overlays",
  description: "Confirms an irreversible action or asks for a choice before continuing.",
  examples: [
    { name: "Delete", note: "Opens over the whole window; Escape or Cancel closes it.", render: () => <Ask /> },
    {
      name: "Choose a project",
      note: "Continue becomes available after a project is chosen.",
      render: () => <ChooseProject />,
    },
  ],
} satisfies ExampleSet;
