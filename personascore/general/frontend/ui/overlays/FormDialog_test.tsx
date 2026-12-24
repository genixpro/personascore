// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** The kit's FormDialog: a named dialog whose form submits once and cannot be closed while it is being sent. */
import { screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { TextField } from "@/general/frontend/ui/forms/fields";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { FormDialog, type FormDialogProps } from "./FormDialog";

function setup(props: Partial<FormDialogProps> = {}) {
  const onSubmit = vi.fn<() => void>();
  const onClose = vi.fn<() => void>();
  const view = renderWithProviders(
    <FormDialog title="Rename workspace" submitLabel="Save name" onSubmit={onSubmit} onClose={onClose} {...props}>
      <TextField label="Workspace name" isRequired autoFocus />
    </FormDialog>,
  );
  return { ...view, onSubmit, onClose };
}

it("starts in its field and submits on Enter once the field is filled", async () => {
  const { user, onSubmit } = setup();
  expect(screen.getByRole("dialog", { name: "Rename workspace" })).toBeTruthy();
  expect(document.activeElement).toBe(screen.getByLabelText("Workspace name"));
  await user.keyboard("{Enter}");
  expect(onSubmit, "a required field left empty holds the submit").not.toHaveBeenCalled();
  await user.keyboard("Acme{Enter}");
  expect(onSubmit).toHaveBeenCalledTimes(1);
});

it("closes on Cancel or Escape without submitting", async () => {
  const { user, onSubmit, onClose } = setup();
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  await user.keyboard("{Escape}");
  expect(onClose).toHaveBeenCalledTimes(2);
  expect(onSubmit).not.toHaveBeenCalled();
});

it("neither closes nor submits again while it is being sent", async () => {
  const { user, onSubmit, onClose } = setup({ isPending: true });
  await user.keyboard("Acme{Enter}{Escape}");
  expect(onSubmit).not.toHaveBeenCalled();
  expect(onClose).not.toHaveBeenCalled();
});

it("says why a submit failed", () => {
  setup({ error: new Error("That name is already in use.") });
  expect(screen.getByRole("alert").textContent).toBe("That name is already in use.");
});
