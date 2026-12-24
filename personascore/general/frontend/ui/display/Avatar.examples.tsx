import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Avatar } from "./Avatar";

export default {
  component: "Avatar",
  group: "display",
  description: "A person's initial, leading their row in a list.",
  examples: [
    { name: "Member", render: () => <Avatar name="Ada" /> },
    { name: "Pending", note: "Invited and not joined yet.", render: () => <Avatar name="sam@example.com" pending /> },
  ],
} satisfies ExampleSet;
