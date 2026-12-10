/** Navigation between a screen's sections when each is a page of its own (compare SectionTabs, where they share one). */
import { NavItem } from "@/general/frontend/ui/controls/Link";
import "./screen.css";

/** One section of a screen that is a page of its own. */
export interface SectionLink {
  /** The section's address. */
  href: string;
  label: string;
  /**
   * Current only at exactly this address, not on the pages below it: for a section whose address the others'
   * begin with (Improve's loops at `/improve`, beside `/improve/optimize`).
   */
  end?: boolean;
}

interface SectionNavProps {
  /** The screen's name; the row is announced as "<screen> sections". */
  screen: string;
  /** The sections, in the order they are shown. */
  sections: readonly SectionLink[];
}

/**
 * Links to a screen's sections, each a page of its own, as one underlined row straight under the header. They look
 * exactly like SectionTabs' tabs, so a screen's sections read the same whether or not they share a page.
 */
export function SectionNav({ screen, sections }: SectionNavProps) {
  return (
    <nav className="section-tabs" aria-label={`${screen} sections`}>
      {sections.map((s) => (
        <NavItem key={s.href} href={s.href} end={s.end} className="section-tab">
          {s.label}
        </NavItem>
      ))}
    </nav>
  );
}
