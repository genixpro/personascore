/**
 * FormDialog: a short form over the screen, for adding to a list or changing one thing about it (inviting a
 * teammate, renaming a workspace). A question about an action already chosen is a ConfirmDialog.
 */
import type { ReactNode } from "react";
import { Dialog, Heading, Modal, ModalOverlay } from "react-aria-components";
import { errorMessage } from "@/general/frontend/backend_api/client";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Form } from "@/general/frontend/ui/forms/fields";
import "./ConfirmDialog.css";

/** Mount it when it opens, so each opening starts with fresh fields. */
export interface FormDialogProps {
  /** Asked for by Cancel or Escape. The caller also closes it when the submit succeeds. */
  onClose: () => void;
  /** What the form does; also the dialog's accessible name. */
  title: string;
  /** The fields. Give the first `autoFocus`. */
  children: ReactNode;
  /** The submit button's words: the action itself ("Send invitation"). */
  submitLabel: string;
  /** Runs once the fields are valid. */
  onSubmit: () => void;
  isSubmitDisabled?: boolean;
  /** The submit is running: it cannot be sent twice, and the dialog cannot be closed. */
  isPending?: boolean;
  /** Why the last submit failed, shown above the buttons with what was typed kept. */
  error?: unknown;
}

/** A modal form. Enter submits it, and focus returns to what opened it. */
export function FormDialog({
  onClose,
  title,
  children,
  submitLabel,
  onSubmit,
  isSubmitDisabled,
  isPending,
  error,
}: FormDialogProps) {
  return (
    // Not dismissable by a click on the scrim, which would lose what was typed.
    <ModalOverlay
      className="confirm-scrim"
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      isKeyboardDismissDisabled={isPending}
    >
      <Modal className="confirm-modal">
        <Dialog className="confirm-dialog">
          <Heading slot="title" className="t-heading" data-size="md">
            {title}
          </Heading>
          <Form
            onSubmit={(event) => {
              event.preventDefault();
              if (!isPending && !isSubmitDisabled) onSubmit();
            }}
          >
            {children}
            {Boolean(error) && (
              <p className="form-error" role="alert">
                {errorMessage(error)}
              </p>
            )}
            <div className="confirm-actions">
              <Button variant="sec" isDisabled={isPending} onPress={onClose}>
                Cancel
              </Button>
              <Button type="submit" variant="pri" isDisabled={isSubmitDisabled} isPending={isPending}>
                {submitLabel}
              </Button>
            </div>
          </Form>
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}
