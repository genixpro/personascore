import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import { Menu, RowMenu, MenuItem, MenuSection, MenuSeparator } from "./Menu";

export default {
  component: "Menu",
  group: "overlays",
  description: "A button that opens a short list of links and actions, such as switching project or signing out.",
  examples: [
    {
      name: "Switcher",
      note: "A titled group of links, a rule, then the way to the full list.",
      render: () => (
        <Menu label="Acme, switch project" trigger="Acme" triggerClassName="field-box">
          <MenuSection title="Other projects">
            <MenuItem href="#globex">Globex</MenuItem>
            <MenuItem href="#initech">Initech</MenuItem>
          </MenuSection>
          <MenuSeparator />
          <MenuItem href="#all">All projects</MenuItem>
        </Menu>
      ),
    },
    {
      name: "Actions",
      note: "Items with a glyph before their text run an action and close the menu.",
      render: () => (
        <Menu label="Account menu" trigger={<UiGlyph name="more" />} triggerClassName="field-box">
          <MenuItem textValue="Switch to dark theme" onAction={() => {}}>
            <UiGlyph name="moon" />
            Switch to dark theme
          </MenuItem>
          <MenuItem onAction={() => {}}>Sign out</MenuItem>
        </Menu>
      ),
    },
    {
      name: "Row actions",
      note: "RowMenu, at the end of a list row.",
      render: () => (
        <RowMenu label="Actions for Ada">
          <MenuItem onAction={() => {}}>Make owner</MenuItem>
          <MenuItem onAction={() => {}}>Remove member</MenuItem>
        </RowMenu>
      ),
    },
  ],
} satisfies ExampleSet;
