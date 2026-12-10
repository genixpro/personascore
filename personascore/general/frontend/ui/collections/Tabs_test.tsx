// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Tab, TabList, TabPanel, Tabs } from "./Tabs";

describe("Tabs", () => {
  it("shows one panel at a time", async () => {
    const { user } = renderWithProviders(
      <Tabs>
        <TabList aria-label="Views">
          <Tab id="tree">By category</Tab>
          <Tab id="files">By file</Tab>
        </TabList>
        <TabPanel id="tree">Tree view</TabPanel>
        <TabPanel id="files">Files view</TabPanel>
      </Tabs>,
    );
    expect(screen.getByRole("tabpanel").textContent).toBe("Tree view");
    await user.click(screen.getByRole("tab", { name: "By file" }));
    expect(screen.getByRole("tabpanel").textContent).toBe("Files view");
  });
});
