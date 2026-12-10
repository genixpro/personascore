// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Tree, TreeNode } from "./Tree";

describe("Tree", () => {
  it("opens and closes rows with the arrow keys", async () => {
    const { user } = renderWithProviders(
      <Tree aria-label="Research" defaultExpandedKeys={[]}>
        <TreeNode id="0" textValue="Persona" content="Persona">
          <TreeNode id="0/0" textValue="Revenue" content="Revenue" />
        </TreeNode>
      </Tree>,
    );
    expect(screen.queryByText("Revenue")).toBeNull();
    await user.tab();
    await user.keyboard("{ArrowRight}");
    expect(screen.getByText("Revenue")).toBeTruthy();
    await user.keyboard("{ArrowLeft}");
    expect(screen.queryByText("Revenue")).toBeNull();
  });
});
