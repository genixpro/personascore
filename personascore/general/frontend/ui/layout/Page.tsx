import type { ReactNode } from "react";
import { cx } from "@/general/frontend/ui/classes";
import "./Page.css";

export interface PageProps {
  className?: string;
  /**
   * `sheet`: printed, the page is its paper sheet (ui/paper/Sheet) alone. Whatever neither is the sheet nor holds it
   * is left off the paper, and the panels and forms around it print flat, as a form handed on would be.
   */
  print?: "sheet";
  children: ReactNode;
}

/**
 * A screen's content area: one fixed gutter from the side navigation, the full width of the window, its blocks a
 * section's space apart. There is deliberately no width option: screens of different widths made the content's
 * left edge jump as people moved between them (Page.css says more).
 */
export function Page({ className, print, children }: PageProps) {
  return (
    <div className={cx("page", className)} data-print={print}>
      {children}
    </div>
  );
}
