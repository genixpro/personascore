// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** FormCard: a form in a card, its actions in a footer row that never stretches across the card. */
import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Button } from "@/general/frontend/ui/controls/Button";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { TextField } from "./fields";
import { FormActions, FormCard } from "./FormCard";

describe("FormCard", () => {
  it("holds its fields and actions in one card", () => {
    const { container } = renderWithProviders(
      <FormCard aria-label="Create a key" actions={<Button type="submit">Create key</Button>}>
        <TextField label="Integration name" />
      </FormCard>,
    );
    const card = container.querySelector(".l-panel");
    expect(card?.querySelector("form")).not.toBeNull();
    expect(card?.querySelector(".form-card-foot")?.textContent).toBe("Create key");
    expect(screen.getByRole("form", { name: "Create a key" })).toBeTruthy();
  });

  it("submits through its footer's submit button", async () => {
    const submit = vi.fn<(event: { preventDefault: () => void }) => void>((event) => event.preventDefault());
    const { user } = renderWithProviders(
      <FormCard aria-label="Rename" onSubmit={submit} actions={<Button type="submit">Save</Button>}>
        <TextField label="Name" />
      </FormCard>,
    );
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(submit).toHaveBeenCalledOnce();
  });
});

describe("FormActions", () => {
  it("is the named action row the design audit lets a multi-card form keep on the page", () => {
    renderWithProviders(
      <FormActions>
        <Button type="submit">Save changes</Button>
      </FormActions>,
    );
    const row = screen.getByRole("group", { name: "Form actions" });
    expect(row.classList.contains("l-form-actions")).toBe(true);
  });
});
