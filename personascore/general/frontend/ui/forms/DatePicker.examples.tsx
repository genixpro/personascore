import { useState } from "react";
import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { DatePicker } from "./DatePicker";

function Close({ initial }: { initial: string | null }) {
  const [value, setValue] = useState<string | null>(initial);
  return <DatePicker label="Expected close" description="Optional" value={value} onChange={setValue} />;
}

export default {
  component: "DatePicker",
  group: "forms",
  description: "A date typed segment by segment or picked from a calendar; values are YYYY-MM-DD.",
  examples: [
    { name: "Set", render: () => <Close initial="2027-06-30" /> },
    { name: "Empty", render: () => <Close initial={null} /> },
  ],
} satisfies ExampleSet;
