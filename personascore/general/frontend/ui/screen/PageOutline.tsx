/**
 * An outline of one long page's sections: a sticky list of jump links beside the content, each with an optional
 * count, marking the section in view. On a narrow screen the same links become a row of chips above the content.
 *
 * Compare SectionTabs, where sections share a page but only one shows at a time, and SectionNav, where each is a
 * page of its own: here every section is on the page at once, and the outline only moves the reader through it.
 */
import { useEffect, useState, type MouseEvent } from "react";
import "./PageOutline.css";

/** One section of the page. Its `id` is the id of the element that holds the section. */
export interface OutlineItem {
  id: string;
  label: string;
  /** How many things the section holds, shown beside its label; left out when it has no count. */
  count?: number;
}

interface PageOutlineProps {
  /** What the outline is of; it is announced as "<label> outline". */
  label: string;
  /** The sections, in the order they appear on the page. */
  items: readonly OutlineItem[];
}

/** The element with this id. An attribute selector, so an id needs no escaping as a CSS identifier would. */
function byId(id: string): HTMLElement | null {
  return document.querySelector<HTMLElement>(`[id="${id.replaceAll('"', String.raw`\"`)}"]`);
}

/**
 * The section in view: of the sections whose element crosses the top part of the window, the first in page order.
 * While none does (between two long sections), the last one seen stays marked. Without IntersectionObserver (an old
 * browser, a test) the first section is marked and pressing a link marks its section.
 */
function useSectionInView(ids: readonly string[]): [string | undefined, (id: string) => void] {
  const [current, setCurrent] = useState<string | undefined>(ids[0]);
  const key = ids.join("\n");
  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    // The sections now in the band. An entry reports only a change, so the set is kept across callbacks.
    const visible = new Set<string>();
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) visible.add(entry.target.id);
          else visible.delete(entry.target.id);
        }
        const first = ids.find((id) => visible.has(id));
        if (first) setCurrent(first);
      },
      // The band a section must cross to count as being read: the top third of the window.
      { rootMargin: "0px 0px -66% 0px" },
    );
    // A section not on the page yet (still loading) is skipped; the next change of `ids` observes it.
    for (const id of ids) {
      const element = byId(id);
      if (element) observer.observe(element);
    }
    return () => observer.disconnect();
    // `key` stands for `ids`: a new array with the same sections must not restart the observer.
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `key` is the content of `ids`
  }, [key]);
  return [current ?? ids[0], setCurrent];
}

/** The outline. The section in view carries `aria-current="location"`, as assistive tech expects of a jump link. */
export function PageOutline({ label, items }: PageOutlineProps) {
  const [current, setCurrent] = useSectionInView(items.map((item) => item.id));

  /**
   * A plain in-page link, not the router's: moving within the page must keep the address (its tab, its filters)
   * as it is. The section is scrolled to and focused, so keyboard and screen-reader users land in it too.
   */
  const jump = (event: MouseEvent<HTMLAnchorElement>, id: string) => {
    const target = byId(id);
    if (!target) return;
    event.preventDefault();
    setCurrent(id);
    if (!target.hasAttribute("tabindex")) target.setAttribute("tabindex", "-1");
    target.scrollIntoView?.({ block: "start" });
    target.focus({ preventScroll: true });
  };

  return (
    <nav className="page-outline" aria-label={`${label} outline`}>
      <ul className="page-outline-list">
        {items.map((item) => (
          <li key={item.id}>
            <a
              className="page-outline-link"
              href={`#${item.id}`}
              aria-current={item.id === current ? "location" : undefined}
              onClick={(event) => jump(event, item.id)}
            >
              <span className="page-outline-label">{item.label}</span>
              {item.count !== undefined && <span className="page-outline-count fig">{item.count}</span>}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}
