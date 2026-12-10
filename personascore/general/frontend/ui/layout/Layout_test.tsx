// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Columns, Grid, Inline, Spacer, Stack } from "./Layout";
import { Panel, Rows } from "./Panel";
import { Section } from "./Section";
import { Count, Fact, Facts, Fig, Heading, Text } from "./Text";

describe("layout boxes", () => {
  it("set their spacing through tokens, never inline styles", () => {
    renderWithProviders(
      <Stack gap="lg" as="section" aria-label="Box">
        <Inline gap="xs" gapY="2xs" align="baseline" justify="between" wrap={false}>
          <span>One</span>
          <Spacer />
          <span>Two</span>
        </Inline>
        <Columns layout="2:1" collapse="lg">
          <div>Main</div>
          <div>Side</div>
        </Columns>
        <Grid min="xs" gap="sm" as="ul">
          <li>Tile</li>
        </Grid>
        <Columns layout="rail" aria-label="With a rail">
          <div>Result</div>
          <div>Beside it</div>
        </Columns>
      </Stack>,
    );
    const stack = screen.getByRole("region", { name: "Box" });
    expect(stack.tagName).toBe("SECTION");
    expect(stack.className).toBe("l-stack");
    expect(stack.dataset.gap).toBe("lg");
    expect(stack.getAttribute("style")).toBeNull();
    const inline = stack.firstElementChild as HTMLElement;
    expect(inline.dataset).toMatchObject({ gap: "xs", gapY: "2xs", align: "baseline", justify: "between", nowrap: "" });
    expect(screen.getByText("Main").parentElement?.dataset).toMatchObject({ layout: "2:1", collapse: "lg" });
    expect(screen.getByRole("list").dataset).toMatchObject({ min: "xs", gap: "sm" });
    expect(screen.getByText("Result").parentElement?.dataset.layout, "a rail at the end of the row").toBe("rail");
  });

  it("marks a card that opens something, so it can lift under the pointer", () => {
    renderWithProviders(<Panel as="article" lift aria-label="Card" />);
    expect(screen.getByRole("article", { name: "Card" }).dataset).toMatchObject({ lift: "" });
  });

  it("frame panels and divide rows", () => {
    renderWithProviders(
      <Panel as="article" padding="sm" featured aria-label="Card">
        <Rows ruledTop padding="md">
          <li>Row</li>
        </Rows>
      </Panel>,
    );
    const panel = screen.getByRole("article", { name: "Card" });
    expect(panel.dataset).toMatchObject({ padding: "sm", featured: "" });
    expect(screen.getByRole("list").dataset).toMatchObject({ padding: "md", ruledTop: "" });
  });
});

describe("text", () => {
  it("separates the outline level from the size", () => {
    renderWithProviders(
      <>
        <Heading level={2} size="xl" ruled>
          Mentions <Count n={1500} />
        </Heading>
        <Text as="p" tone="muted" size="xs" weight="semibold" truncate>
          Note
        </Text>
        <Fig size="lg">$212,000</Fig>
      </>,
    );
    const heading = screen.getByRole("heading", { level: 2 });
    expect(heading.dataset).toMatchObject({ size: "xl", ruled: "" });
    expect(heading.textContent).toBe("Mentions  1,500");
    expect(screen.getByText("Note").dataset).toMatchObject({
      tone: "muted",
      size: "xs",
      weight: "semibold",
      truncate: "",
    });
    expect(screen.getByText("$212,000").className).toBe("fig");
  });

  it("writes labels and values as a description list", () => {
    renderWithProviders(
      <Facts layout="side">
        <Fact label="Expected close">30 Jun 2027</Fact>
      </Facts>,
    );
    expect(screen.getByRole("term").textContent).toBe("Expected close");
    expect(screen.getByRole("definition").textContent).toBe("30 Jun 2027");
  });
});

describe("Section", () => {
  it("is a region named by its heading, with count, actions and a note", () => {
    renderWithProviders(
      <Section
        title="Mentions"
        count={3}
        level={3}
        note="Every place it was read."
        actions={<button type="button">Copy</button>}
        ruled
      >
        <p>Body</p>
      </Section>,
    );
    const region = screen.getByRole("region", { name: "Mentions 3" });
    expect(region.querySelector("h3")).not.toBeNull();
    expect(screen.getByRole("button", { name: "Copy" })).toBeTruthy();
    expect(screen.getByText("Every place it was read.")).toBeTruthy();
  });

  it("marks its heading row and note as the page-level frame the design audit allows outside a card", () => {
    const { container } = renderWithProviders(
      <Section title="Keys" note="Each integration has its own." actions={<button type="button">Help</button>}>
        <p>Body</p>
      </Section>,
    );
    expect(container.querySelector(".l-section-head")?.textContent).toContain("Keys");
    expect(container.querySelector(".l-section-note")?.textContent).toBe("Each integration has its own.");
  });

  it("puts its content in a card when asked, so nothing lands bare on the page", () => {
    const { container } = renderWithProviders(
      <Section title="Balance" card>
        <p>8 scores</p>
      </Section>,
    );
    const card = container.querySelector<HTMLElement>(".l-panel");
    expect(card?.textContent).toBe("8 scores");
    expect(card?.dataset.padding).toBe("md");
    expect(card?.querySelector("h2")).toBeNull();
  });

  it("gives a flush card no padding, for a list or table whose rows run edge to edge", () => {
    const { container } = renderWithProviders(
      <Section title="History" card="flush">
        <p>Rows</p>
      </Section>,
    );
    expect(container.querySelector<HTMLElement>(".l-panel")?.dataset.padding).toBe("none");
  });
});
