import type { ReactNode } from "react";
import { Dialog, Heading, Modal, ModalOverlay } from "react-aria-components";
import { Button } from "@/general/frontend/ui/controls/Button";
import "./ConfirmDialog.css";

/** A controlled confirmation: the caller owns `isOpen`, runs the action in `onConfirm` and closes it when done. */
export interface ConfirmDialogProps {
  isOpen: boolean;
  onOpenChange: (isOpen: boolean) => void;
  /** The question, as a heading; it is also the dialog's accessible name. */
  title: string;
  /** What will happen, and anything the person must do before confirming (such as typing a name). */
  children: ReactNode;
  /** The confirm button's words: the action itself ("Delete project"), never "OK" or "Yes". */
  confirmLabel: string;
  /** Use a primary action for a routine choice, or danger for an irreversible action. */
  variant?: "pri" | "danger";
  cancelLabel?: string;
  onConfirm: () => void;
  /** Disables the confirm button until the person has done what `children` asks. */
  isConfirmDisabled?: boolean;
  /** The action is running: confirm shows it and ignores presses, and the dialog cannot be closed. */
  isPending?: boolean;
}

/**
 * A modal for confirming an action or making a choice before continuing. Irreversible actions use an alert dialog
 * so screen readers announce that an answer is needed. Focus stays inside while open and returns to the trigger.
 * Escape and Cancel close it, except while the action runs.
 */
export function ConfirmDialog({
  isOpen,
  onOpenChange,
  title,
  children,
  confirmLabel,
  variant = "danger",
  cancelLabel = "Cancel",
  onConfirm,
  isConfirmDisabled,
  isPending,
}: ConfirmDialogProps) {
  return (
    // Not dismissable by a click on the scrim: a stray click must not count as an answer to a destructive question.
    // Escape still closes it, unless the action is already running and closing would hide its outcome.
    <ModalOverlay
      className="confirm-scrim"
      isOpen={isOpen}
      onOpenChange={onOpenChange}
      isKeyboardDismissDisabled={isPending}
    >
      <Modal className="confirm-modal">
        <Dialog role={variant === "danger" ? "alertdialog" : "dialog"} className="confirm-dialog">
          {/* slot="title" makes React Aria name the dialog after this heading (aria-labelledby). */}
          <Heading slot="title" className="t-heading" data-size="md">
            {title}
          </Heading>
          <div className="confirm-body">{children}</div>
          <div className="confirm-actions">
            <Button variant="sec" isDisabled={isPending} onPress={() => onOpenChange(false)}>
              {cancelLabel}
            </Button>
            <Button variant={variant} isDisabled={isConfirmDisabled} isPending={isPending} onPress={onConfirm}>
              {confirmLabel}
            </Button>
          </div>
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}
