import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Text } from "@/general/frontend/ui/layout/Text";
import { SidePanel } from "./SidePanel";

export default {
  component: "SidePanel",
  group: "overlays",
  description: "A non-modal panel docked right: the page beside it stays usable. Escape closes it.",
  examples: [
    {
      name: "A source",
      note: "Shown inside the frame here; in the app it docks to the window.",
      render: () => (
        <div className="gallery-tall">
          <SidePanel
            eyebrow="Source · Web page"
            title="Pricing page, captured 24 Nov 2026"
            onClose={() => {}}
            closeLabel="Close source viewer"
          >
            <Text as="p" tone="muted">
              The quoted page appears here.
            </Text>
          </SidePanel>
        </div>
      ),
    },
    {
      name: "Compact summary",
      note: "A short status summary fits its content.",
      render: () => (
        <div className="gallery-tall">
          <SidePanel
            title="Research status"
            eyebrow="Acme launch"
            onClose={() => {}}
            closeLabel="Close research status"
            compact
          >
            <Text as="p">Research reflects the latest brief.</Text>
            <Text as="p" tone="muted">
              Last updated 24 Nov 2026, 09:19
            </Text>
          </SidePanel>
        </div>
      ),
    },
  ],
} satisfies ExampleSet;
