// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { User } from "@react-aria/test-utils";
import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { DatePicker } from "./DatePicker";
import { Checkbox, Form, Select, TextArea, TextField } from "./fields";

const testUser = new User({ interactionType: "keyboard" });

describe("Select", () => {
  it("opens, picks an option by keyboard and reports it", async () => {
    const onChange = vi.fn<(value: string | number) => void>();
    renderWithProviders(
      <Select
        label="Buying role"
        value="all"
        onChange={onChange}
        options={[
          { id: "all", label: "All types" },
          { id: "party", label: "Party" },
          { id: "contract", label: "Contract" },
        ]}
      />,
    );
    const tester = testUser.createTester("Select", {
      root: screen.getByText("Buying role").closest(".field-select") as HTMLElement,
    });
    expect(tester.getTrigger().textContent).toContain("All types");
    await tester.toggleOptionSelection({ option: "Contract" });
    expect(onChange).toHaveBeenCalledWith("contract");
  });
});

describe("TextField, Checkbox and DatePicker", () => {
  it("label their controls and report changes", async () => {
    const onText = vi.fn<(value: string) => void>();
    const onCheck = vi.fn<(value: boolean) => void>();
    const onDate = vi.fn<(value: string | null) => void>();
    const { user } = renderWithProviders(
      <>
        <TextField label="Project name" onChange={onText} isRequired />
        <Checkbox onChange={onCheck}>Changed since written</Checkbox>
        <DatePicker label="Expected close" value="2026-03-31" onChange={onDate} />
      </>,
    );
    await user.type(screen.getByRole("textbox", { name: "Project name" }), "Acme");
    expect(onText).toHaveBeenLastCalledWith("Acme");
    await user.click(screen.getByRole("checkbox", { name: "Changed since written" }));
    expect(onCheck).toHaveBeenCalledWith(true);
    const year = screen.getByRole("spinbutton", { name: /year/i });
    expect(year.textContent).toBe("2026");
    await user.click(year);
    await user.keyboard("{ArrowUp}");
    expect(onDate).toHaveBeenLastCalledWith("2027-03-31");
  });
});

describe("TextArea", () => {
  /** The multi-line field behaves as the single-line one does: labelled, described, and reporting what is typed. */
  it("labels its multi-line box, links its description and reports every line typed", async () => {
    const onChange = vi.fn<(value: string) => void>();
    const { user } = renderWithProviders(
      <TextArea label="Brief" description="What the product does." rows={4} onChange={onChange} />,
    );
    const box = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Brief" });
    expect(box.tagName, "a text area, so Enter starts a new line").toBe("TEXTAREA");
    expect(box.rows, "the starting height is the caller's").toBe(4);
    expect(
      document.getElementById(box.getAttribute("aria-describedby") ?? "")?.textContent,
      "the description is read out with the field",
    ).toBe("What the product does.");
    await user.type(box, "Line one{Enter}Line two");
    expect(onChange, "both lines are reported, with the line break kept").toHaveBeenLastCalledWith(
      "Line one\nLine two",
    );
  });

  /** Enter in a text area must not submit the form around it, or a brief could never hold two lines. */
  it("does not submit its form on Enter", async () => {
    const onSubmit = vi.fn<(e: { preventDefault: () => void }) => void>((e) => e.preventDefault());
    const { user } = renderWithProviders(
      <Form onSubmit={onSubmit}>
        <TextArea label="Brief" />
      </Form>,
    );
    await user.type(screen.getByRole("textbox", { name: "Brief" }), "One{Enter}");
    expect(onSubmit, "Enter in a text area is a new line, not a submit").not.toHaveBeenCalled();
  });
});

describe("Checkbox with a description", () => {
  it("is named by its label alone and described by its line", () => {
    renderWithProviders(<Checkbox description="Only statements tied to a page">Well evidenced</Checkbox>);
    expect(
      screen.getByRole("checkbox", { name: "Well evidenced", description: "Only statements tied to a page" }),
      "the label names it and the line describes it",
    ).toBeTruthy();
  });
});
