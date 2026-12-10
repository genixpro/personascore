import type { ReactNode } from "react";
import { Dialog, Modal, ModalOverlay } from "react-aria-components";
import "./Drawer.css";

/** A controlled drawer: the caller owns `isOpen` and is told through `onOpenChange` when the user closes it. */
export interface DrawerProps {
  isOpen: boolean;
  onOpenChange: (isOpen: boolean) => void;
  /** Required: a dialog needs an accessible name, and the drawer has no visible heading to take it from. */
  "aria-label": string;
  id?: string;
  children: ReactNode;
}

/**
 * A modal panel that slides in from the left edge, over a scrim. Focus stays inside while it is
 * open; Escape, a click on the scrim, or `onOpenChange(false)` closes it, and focus goes back to
 * whatever opened it.
 */
export function Drawer({ isOpen, onOpenChange, children, id, ...rest }: DrawerProps) {
  return (
    // isDismissable: a click on the scrim closes it, as the docstring promises (React Aria's default is not to).
    <ModalOverlay className="drawer-scrim" isOpen={isOpen} onOpenChange={onOpenChange} isDismissable>
      <Modal className="drawer-modal">
        <Dialog id={id} className="drawer-dialog" aria-label={rest["aria-label"]}>
          {children}
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}
