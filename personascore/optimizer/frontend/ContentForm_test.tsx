// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Typing content of a format, and reading it back: each kind's control, several answers, and a group's fields. */
import { screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { ContentForm } from "./ContentForm";
import { ContentView } from "./ContentView";
import { blankContent, type Content } from "./fields";
import { HERO_FIELDS, PRICING_FIELDS } from "./optimizer_testing";
import type { FormatField } from "@/general/frontend/backend_api/types";

/** The form over state of its own, with the content it holds shown as the read-only view lays it out. */
function Harness({ fields }: { fields: FormatField[] }) {
  const [value, setValue] = useState<Content>(() => blankContent(fields));
  return (
    <>
      <ContentForm fields={fields} value={value} onChange={setValue} />
      <div role="note" aria-label="Content">
        {JSON.stringify(value)}
      </div>
      <section aria-label="As shown">
        <ContentView fields={fields} content={value} lead />
      </section>
    </>
  );
}

const held = () => JSON.parse(screen.getByLabelText("Content").textContent ?? "{}") as Content;

describe("ContentForm", () => {
  it("counts a text field's characters against its limit as they are typed", async () => {
    const { user } = renderWithProviders(<Harness fields={HERO_FIELDS} />);
    const headline = screen.getByRole("textbox", { name: "Headline" });
    expect(headline.getAttribute("aria-describedby")).toBeTruthy();
    expect(screen.getByText("Up to 60 characters. 0 of 60 used.")).toBeTruthy();
    await user.type(headline, "Know your numbers");
    expect(screen.getByText("Up to 60 characters. 17 of 60 used.")).toBeTruthy();
    expect(held()).toEqual({ headline: "Know your numbers", subheadline: "" });
    const shown = within(screen.getByRole("region", { name: "As shown" }));
    expect(shown.getByText("Know your numbers")).toBeTruthy();
    expect(shown.getByText("Empty"), "an empty answer is said, not left as a gap").toBeTruthy();
  });

  it("gives each kind its control inside a group, and adds and removes whole answers within the field's bounds", async () => {
    const { user } = renderWithProviders(<Harness fields={PRICING_FIELDS} />);
    // Two plans at least, so both start out there and neither can be removed.
    expect(screen.getAllByRole("group", { name: /^Plans \d$/ })).toHaveLength(2);
    expect(screen.getByRole("button", { name: "Remove Plans 1" }).hasAttribute("disabled")).toBe(true);
    await user.type(screen.getByRole("textbox", { name: "Plans 1, Name" }), "Solo");
    await user.type(screen.getByRole("textbox", { name: "Plans 1, Price" }), "9");
    await user.click(screen.getByRole("button", { name: /Plans 1, Billed/ }));
    await user.click(screen.getByRole("option", { name: "Yearly" }));
    await user.click(screen.getByRole("checkbox", { name: "Plans 1, Most popular" }));
    await user.click(screen.getByRole("button", { name: "Add another Plans" }));
    expect(screen.queryByRole("button", { name: "Add another Plans" }), "three plans at most").toBeNull();
    await user.click(screen.getByRole("button", { name: "Remove Plans 2" }));
    const plans = held().plans as Content[];
    expect(plans).toHaveLength(2);
    // The price is sent as typed; the server reads the number and checks it against the field's limits.
    expect(plans[0]).toEqual({ name: "Solo", price: "9", billed: "Yearly", popular: true });
    const shown = within(screen.getByRole("region", { name: "As shown" }));
    expect(shown.getByText("Solo")).toBeTruthy();
    expect(shown.getByText("Yes")).toBeTruthy();
    expect(shown.getAllByRole("listitem")).toHaveLength(2);
  });
});
