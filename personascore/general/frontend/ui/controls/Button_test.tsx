// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Button } from "./Button";

describe("Button", () => {
  it("runs onPress from the keyboard and carries the variant class", async () => {
    const onPress = vi.fn<() => void>();
    const { user } = renderWithProviders(
      <Button variant="pri" size="sm" onPress={onPress}>
        Run
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Run" });
    expect(button.className).toBe("btn btn-pri btn-sm");
    await user.tab();
    await user.keyboard("{Enter}");
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it("gives the quiet and danger variants their own class", () => {
    renderWithProviders(
      <>
        <Button variant="quiet">Later</Button>
        <Button variant="danger">Delete project</Button>
      </>,
    );
    expect(screen.getByRole("button", { name: "Later" }).className).toBe("btn btn-quiet");
    expect(screen.getByRole("button", { name: "Delete project" }).className).toBe("btn btn-danger");
  });
});
