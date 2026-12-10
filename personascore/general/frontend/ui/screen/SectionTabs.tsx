/** Tabs between a screen's sections when they share one page (compare SectionNav, where each is a page). */
import type { Key, ReactNode } from "react";
// React Aria's own tabs rather than the kit's Tabs: those draw the joined control used for views and filters,
// and a screen's sections take SectionNav's underlined look instead (screen.css). Wrapping them here, in the kit,
// is what keeps pages from reaching for React Aria themselves.
import { Tab, TabList, TabPanel, Tabs } from "react-aria-components";
import "./screen.css";

/** One section of a screen that shares its page with the others. */
export interface SectionTab {
  id: string;
  label: string;
}

interface SectionTabsProps {
  /** The screen's name; the row is announced as "<screen> sections". */
  screen: string;
  /** The sections, in the order they are shown. */
  sections: readonly SectionTab[];
  selected: string;
  onChange: (section: string) => void;
  /** The selected section's content. */
  children: ReactNode;
}

/**
 * Tabs for a screen's sections. The selection is the caller's, usually kept in the URL. They look exactly like
 * SectionNav's links, so moving between a screen whose sections share a page and one whose sections are pages
 * shows the same row.
 */
export function SectionTabs({ screen, sections, selected, onChange, children }: SectionTabsProps) {
  return (
    // Controlled: the caller owns the selection (usually from the URL), so a reload or a shared link keeps the tab.
    <Tabs className="section-tabs-group" selectedKey={selected} onSelectionChange={(k: Key) => onChange(String(k))}>
      <TabList className="section-tabs" aria-label={`${screen} sections`}>
        {sections.map((s) => (
          <Tab key={s.id} id={s.id} className="section-tab">
            {s.label}
          </Tab>
        ))}
      </TabList>
      {sections.map((s) => (
        <TabPanel key={s.id} id={s.id} className="section-panel">
          {/* Only the selected panel gets the content: the caller renders one section's content, not all of them. */}
          {s.id === selected ? children : null}
        </TabPanel>
      ))}
    </Tabs>
  );
}
