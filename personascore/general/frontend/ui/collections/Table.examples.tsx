import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Fig } from "@/general/frontend/ui/layout/Text";
import { Cell, Column, Row, Table, TableBody, TableHeader } from "./Table";

const PROJECTS = [
  { id: "a", name: "Acme launch", product: "acme.example", personas: 18 },
  { id: "b", name: "Aria relaunch", product: "aria.example", personas: 0 },
];

export default {
  component: "Table",
  group: "collections",
  description: "An interactive table: one tab stop, arrow keys between rows, Enter runs the row's action.",
  examples: [
    {
      name: "Rows that link",
      note: "A read-only table of figures stays a native <table>; use this when rows do something.",
      render: () => (
        <div className="table-wrap">
          <Table aria-label="Projects">
            <TableHeader>
              <Column isRowHeader>Project</Column>
              <Column>Product</Column>
              <Column className="num">Personas</Column>
            </TableHeader>
            <TableBody items={PROJECTS}>
              {(d) => (
                <Row id={d.id} href="/__ui">
                  <Cell>
                    <span className="row-link">{d.name}</span>
                  </Cell>
                  <Cell>{d.product}</Cell>
                  <Cell className="num">
                    <Fig>{d.personas}</Fig>
                  </Cell>
                </Row>
              )}
            </TableBody>
          </Table>
        </div>
      ),
    },
    {
      name: "Single selection",
      render: () => (
        <div className="table-wrap">
          <Table aria-label="Personas" selectionMode="single" defaultSelectedKeys={["b"]}>
            <TableHeader>
              <Column isRowHeader>Persona</Column>
              <Column className="num">Score</Column>
            </TableHeader>
            <TableBody>
              <Row id="a">
                <Cell>Head of Growth</Cell>
                <Cell className="num">
                  <Fig>61.4</Fig>
                </Cell>
              </Row>
              <Row id="b">
                <Cell>Data analyst</Cell>
                <Cell className="num">
                  <Fig>48.0</Fig>
                </Cell>
              </Row>
            </TableBody>
          </Table>
        </div>
      ),
    },
  ],
} satisfies ExampleSet;
