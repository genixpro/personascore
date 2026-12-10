/** The kit's Tabs, TabList, Tab and TabPanel: React Aria's tabs with the brand's look (Tabs.css). */
import {
  Tab as AriaTab,
  TabList as AriaTabList,
  TabPanel as AriaTabPanel,
  Tabs as AriaTabs,
  type TabListProps,
  type TabPanelProps,
  type TabProps,
  type TabsProps,
} from "react-aria-components";
import { withClass } from "@/general/frontend/ui/classes";
import "./Tabs.css";

/**
 * Views of one thing, one shown at a time. Arrow keys move between tabs. A tab with an `href`
 * is a page of its own: give the Tabs a `selectedKey` taken from the URL.
 */
export function Tabs({ className, ...props }: TabsProps) {
  return <AriaTabs {...props} className={withClass("tabs", className)} />;
}

/** The row of tabs. Needs an `aria-label` naming what the tabs switch between. */
export function TabList<T extends object>({ className, ...props }: TabListProps<T>) {
  return <AriaTabList {...props} className={withClass("tab-list", className)} />;
}

/** One tab; its `id` matches the TabPanel it shows. */
export function Tab({ className, ...props }: TabProps) {
  return <AriaTab {...props} className={withClass("tab", className)} />;
}

/** The content of one tab. React Aria makes it focusable when it holds nothing focusable, so Tab reaches it. */
export function TabPanel({ className, ...props }: TabPanelProps) {
  return <AriaTabPanel {...props} className={withClass("tab-panel", className)} />;
}
