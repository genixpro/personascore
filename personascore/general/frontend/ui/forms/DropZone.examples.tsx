import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Text } from "@/general/frontend/ui/layout/Text";
import { FileDrop } from "./DropZone";

export default {
  component: "FileDrop",
  group: "forms",
  description: "A drop target with a button that opens the file chooser; keyboard users can focus and paste.",
  examples: [
    {
      name: "Ready",
      render: () => (
        <FileDrop aria-label="Drop your files here" chooseLabel="Choose files" accept={[".pdf"]} onFiles={() => {}}>
          <p className="dropzone-title">Drop your files here</p>
          <Text as="p" tone="muted">
            PDF, XLSX or CSV. Many files at once is fine.
          </Text>
        </FileDrop>
      ),
    },
    {
      name: "Disabled",
      note: "While an upload runs.",
      render: () => (
        <FileDrop aria-label="Uploading" chooseLabel="Choose files" isDisabled onFiles={() => {}}>
          <p className="dropzone-title">Uploading…</p>
        </FileDrop>
      ),
    },
  ],
} satisfies ExampleSet;
