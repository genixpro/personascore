// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The kit's ConfirmDialog: named by its title, announced as an alert dialog, confirm runs the action, Cancel and
 * Escape close it without running anything, and nothing can close it while the action runs.
 */
import { screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { ConfirmDialog } from "./ConfirmDialog";

/** An open dialog whose state is shown on the page, so a test can see when it closes. */
function Harness({
  onConfirm,
  isPending = false,
  disabled = false,
}: {
  onConfirm: () => void;
  isPending?: boolean;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(true);
  return (
    <>
      <p>{open ? "open" : "closed"}</p>
      <ConfirmDialog
        isOpen={open}
        onOpenChange={setOpen}
        title="Delete this project?"
        confirmLabel="Delete project"
        onConfirm={onConfirm}
        isPending={isPending}
        isConfirmDisabled={disabled}
      >
        <p>This cannot be undone.</p>
      </ConfirmDialog>
    </>
  );
}

describe("ConfirmDialog", () => {
  it("is an alert dialog named by its title, and confirm runs the action", async () => {
    const onConfirm = vi.fn<() => void>();
    const { user } = renderWithProviders(<Harness onConfirm={onConfirm} />);
    const dialog = screen.getByRole("alertdialog", { name: "Delete this project?" });
    await user.click(within(dialog).getByRole("button", { name: "Delete project" }));
    expect(onConfirm, "pressing the confirm button should run the action once").toHaveBeenCalledTimes(1);
  });

  it("draws the confirm as the danger action, since it cannot be undone", () => {
    renderWithProviders(<Harness onConfirm={vi.fn<() => void>()} />);
    const confirm = screen.getByRole("button", { name: "Delete project" });
    expect(confirm.className, "an irreversible confirm is the danger variant, not the primary").toContain("btn-danger");
  });

  it("closes on Cancel without running the action", async () => {
    const onConfirm = vi.fn<() => void>();
    const { user } = renderWithProviders(<Harness onConfirm={onConfirm} />);
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByText("closed"), "Cancel should close the dialog").toBeTruthy();
    expect(onConfirm, "Cancel must not run the action").not.toHaveBeenCalled();
  });

  it("closes on Escape without running the action", async () => {
    const onConfirm = vi.fn<() => void>();
    const { user } = renderWithProviders(<Harness onConfirm={onConfirm} />);
    await user.keyboard("{Escape}");
    expect(screen.getByText("closed"), "Escape should close the dialog").toBeTruthy();
    expect(onConfirm, "Escape must not run the action").not.toHaveBeenCalled();
  });

  it("cannot be confirmed while disabled, nor closed while the action runs", async () => {
    const onConfirm = vi.fn<() => void>();
    const { user, rerender } = renderWithProviders(<Harness onConfirm={onConfirm} disabled />);
    await user.click(screen.getByRole("button", { name: "Delete project" }));
    expect(onConfirm, "a disabled confirm button must not run the action").not.toHaveBeenCalled();
    rerender(<Harness onConfirm={onConfirm} isPending />);
    await user.keyboard("{Escape}");
    expect(screen.getByText("open"), "Escape must not close the dialog while the action runs").toBeTruthy();
    expect(
      screen.getByRole<HTMLButtonElement>("button", { name: "Cancel" }).disabled,
      "Cancel should be disabled while the action runs",
    ).toBe(true);
  });
});
