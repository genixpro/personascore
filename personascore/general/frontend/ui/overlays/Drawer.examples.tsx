import { useState } from "react";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Drawer } from "./Drawer";

function Menu() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button size="sm" onPress={() => setOpen(true)}>
        Open the drawer
      </Button>
      <Drawer isOpen={open} onOpenChange={setOpen} aria-label="Menu">
        <Stack gap="sm" className="side-nav-body">
          <Button onPress={() => setOpen(false)}>Close</Button>
        </Stack>
      </Drawer>
    </>
  );
}

export default {
  component: "Drawer",
  group: "overlays",
  description: "A modal panel from the left (the menu on phones). Focus stays inside; Escape closes it.",
  examples: [{ name: "Menu", note: "Opens over the whole window.", render: () => <Menu /> }],
} satisfies ExampleSet;
