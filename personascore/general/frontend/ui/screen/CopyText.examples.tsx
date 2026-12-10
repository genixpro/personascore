import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { CopyText } from "./CopyText";

export default {
  component: "CopyText",
  group: "screen",
  description: "Copies a list as plain text with its sources, and says whether it worked.",
  examples: [{ name: "Copy", render: () => <CopyText text={() => "1. Please provide monthly bank statements."} /> }],
} satisfies ExampleSet;
