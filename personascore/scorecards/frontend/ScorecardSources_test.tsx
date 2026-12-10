// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** Based on with a card reads the same everywhere: the panel, chosen personas, a committee, or no one in particular. */
import { render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ScorecardAuthoringSource, SourcePersonaOut } from "@/general/frontend/backend_api/types";
import { ScorecardSources, sourceText } from "./ScorecardSources";

const founder: SourcePersonaOut = {
  persona_ref: null,
  persona_id: "per_1",
  name: "Founder",
  color: "coral",
  character: null,
};
const finance: SourcePersonaOut = {
  persona_ref: null,
  persona_id: "per_2",
  name: "Finance lead",
  color: "teal",
  character: null,
};
const procurement: ScorecardAuthoringSource = { kind: "committee", persona_ids: [], committee_id: "com_1" };

it("names the audience in words when it names no personas", () => {
  expect(sourceText({ authoring_source: { kind: "none", persona_ids: [] }, source_personas: [] })).toBe("No source");
});

it("lists chosen personas by name, and says so when all have left the project", () => {
  const chosen: ScorecardAuthoringSource = { kind: "personas", persona_ids: ["per_1", "per_2"] };
  expect(sourceText({ authoring_source: chosen, source_personas: [founder, finance] })).toBe("Founder, Finance lead");
  expect(sourceText({ authoring_source: { kind: "personas", persona_ids: ["per_9"] }, source_personas: [] })).toBe(
    "Personas no longer in the project",
  );
});

it("names a saved committee, and says so when it has been deleted", () => {
  expect(sourceText({ authoring_source: procurement, source_personas: [founder], committee_name: "Procurement" })).toBe(
    "Procurement",
  );
  expect(sourceText({ authoring_source: procurement, source_personas: [], committee_name: null })).toBe(
    "A committee that no longer exists",
  );
});

it("shows a chip for each chosen persona", () => {
  render(
    <ScorecardSources
      authoring_source={{ kind: "personas", persona_ids: ["per_1", "per_2"] }}
      source_personas={[founder, finance]}
    />,
  );
  expect(screen.getByText("Founder")).toBeTruthy();
  expect(screen.getByText("Finance lead")).toBeTruthy();
});

it("shows a committee's name before a chip for each of its members", () => {
  const { container } = render(
    <ScorecardSources
      authoring_source={procurement}
      source_personas={[founder, finance]}
      committee_name="Procurement"
    />,
  );
  const shown = within(container);
  expect(shown.getByText("Procurement:")).toBeTruthy();
  expect(shown.getByText("Finance lead")).toBeTruthy();
});
