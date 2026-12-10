// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Button } from "@/general/frontend/ui/controls/Button";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { Cell, Column, Row, Table, TableBody, TableHeader } from "./Table";

describe("Table", () => {
  it("is one tab stop, moves by row with arrows, and runs the row action on Enter", async () => {
    const onRowAction = vi.fn<(key: string | number) => void>();
    const { user } = renderWithProviders(
      <Table aria-label="Personas" onRowAction={onRowAction}>
        <TableHeader>
          <Column isRowHeader>Persona</Column>
          <Column>Source</Column>
        </TableHeader>
        <TableBody>
          <Row id="F-1">
            <Cell>Revenue ties</Cell>
            <Cell>
              <Button variant="link">[ a.pdf · p. 2 ]</Button>
            </Cell>
          </Row>
          <Row id="F-2">
            <Cell>Customer concentration</Cell>
            <Cell>None</Cell>
          </Row>
        </TableBody>
      </Table>,
    );
    expect(within(screen.getByRole("grid")).getAllByRole("row")).toHaveLength(3);
    await user.tab();
    await user.keyboard("{ArrowDown}");
    await user.keyboard("{Enter}");
    expect(onRowAction).toHaveBeenCalledWith("F-2");
  });
});
