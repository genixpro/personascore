import { useEffect, useId, useRef, type ReactNode } from "react";
import { Dialog, Heading } from "react-aria-components";
import { IconButton } from "@/general/frontend/ui/controls/IconButton";
import "./SidePanel.css";

export interface SidePanelProps {
  /** The heading text; it also names the panel for screen readers. */
  title: ReactNode;
  titleClassName?: string;
  /** A line above the heading, such as what kind of thing is shown. */
  eyebrow?: ReactNode;
  onClose: () => void;
  closeLabel: string;
  /** When this changes, focus moves to the Close button (the panel now shows something else). */
  focusKey?: unknown;
  /** Fit short summaries to their content while keeping them inside the viewport. */
  compact?: boolean;
  children: ReactNode;
}

/**
 * A non-modal panel docked to the right edge: the page beside it stays usable, so the reader can
 * work with the source and the analysis side by side. Escape closes it from anywhere on the page
 * and marks the key event handled, so a page's own Escape handling can step aside.
 */
export function SidePanel({
  title,
  titleClassName,
  eyebrow,
  onClose,
  closeLabel,
  focusKey,
  compact,
  children,
}: SidePanelProps) {
  const headingId = useId();
  const closeRef = useRef<HTMLButtonElement>(null);

  // On the document, not the panel: the panel is non-modal, so focus is often on the page beside it, and Escape
  // should still close it. A handler that already took this Escape (defaultPrevented, e.g. a menu or popover
  // closing) wins; marking it handled here lets later handlers step aside in turn.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.defaultPrevented) {
        e.preventDefault();
        onClose();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  // Runs on mount and whenever focusKey changes, so keyboard and screen-reader users land in the panel when it
  // opens or shows something new. preventScroll keeps the page where the reader was.
  useEffect(() => {
    closeRef.current?.focus({ preventScroll: true });
  }, [focusKey]);

  return (
    <aside className="side-panel" data-compact={compact} aria-labelledby={headingId}>
      {/* Name both the landmark and dialog from the same heading. The surrounding page stays usable. */}
      <Dialog className="side-panel-dialog" aria-labelledby={headingId}>
        <header className="side-panel-head">
          <div className="side-panel-head-text">
            {eyebrow && <p className="label">{eyebrow}</p>}
            <Heading id={headingId} slot="title" className={titleClassName}>
              {title}
            </Heading>
          </div>
          {/* No tooltip: this button takes focus as the panel opens, and its tip would take the Escape that closes it. */}
          <IconButton
            ref={closeRef}
            glyph="close"
            label={closeLabel}
            tooltip={false}
            onPress={onClose}
            aria-keyshortcuts="Escape"
          />
        </header>
        <div className="side-panel-body">{children}</div>
      </Dialog>
    </aside>
  );
}
