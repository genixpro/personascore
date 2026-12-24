// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** A person's initial, drawn as decoration beside their name. */
import { expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Avatar } from "./Avatar";

it.each([
  ["ada@example.com", "A"],
  ["  élise", "É"],
  ["", "?"],
])("draws the initial of %j, hidden from assistive technology", (name, shown) => {
  const { container } = renderWithProviders(<Avatar name={name} />);
  const avatar = container.querySelector(".avatar");
  expect(avatar?.textContent).toBe(shown);
  expect(avatar?.getAttribute("aria-hidden")).toBe("true");
});
