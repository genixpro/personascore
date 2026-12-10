// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { FileDrop } from "./DropZone";

describe("FileDrop", () => {
  it("hands over the files chosen with its button, and names the drop target", async () => {
    const onFiles = vi.fn<(files: File[]) => void>();
    const { user } = renderWithProviders(
      <FileDrop aria-label="Drop your files here" chooseLabel="Choose files" accept={[".pdf"]} onFiles={onFiles}>
        <p>Drop files</p>
      </FileDrop>,
    );
    expect(screen.getByRole("button", { name: "Choose files" })).toBeTruthy();
    const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
    expect(input.accept).toBe(".pdf");
    expect(input.multiple).toBe(true);
    const file = new File(["%PDF"], "cim.pdf", { type: "application/pdf" });
    await user.upload(input, file);
    expect(onFiles).toHaveBeenCalledWith([file]);
  });
});
