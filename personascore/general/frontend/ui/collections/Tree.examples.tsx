import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Tree, TreeNode } from "./Tree";

export default {
  component: "Tree",
  group: "collections",
  description: "An outline: arrows move, Right opens or steps in, Left closes or steps out.",
  examples: [
    {
      name: "Open and closed branches",
      note: "Always give a node its children; closed branches are hidden by the tree.",
      render: () => (
        <Tree aria-label="Research" defaultExpandedKeys={["0", "0/0"]}>
          <TreeNode id="0" textValue="Persona" content="Persona: Head of Growth">
            <TreeNode id="0/0" textValue="Pain" content="Pain point: reporting takes a day a week">
              <TreeNode id="0/0/0" textValue="Source" content="Source: forum thread, quoted" />
            </TreeNode>
            <TreeNode id="0/1" textValue="Objection" content="Objection: another dashboard to check">
              <TreeNode id="0/1/0" textValue="Review" content="Source: product review, quoted" />
            </TreeNode>
          </TreeNode>
        </Tree>
      ),
    },
  ],
} satisfies ExampleSet;
