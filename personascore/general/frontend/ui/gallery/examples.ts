import type { ReactNode } from "react";

/** One way a kit component looks or behaves, shown in the gallery. */
export interface Example {
  /** What this example shows, in a few words: "Primary", "Disabled", "With a count". */
  name: string;
  /** When to use it, or what to notice. */
  note?: string;
  /** The example itself. It renders inside a frame that is its own `main` container. */
  render: () => ReactNode;
}

/** The examples of one kit component: the default export of `<Name>.examples.tsx`, beside the component. */
export interface ExampleSet {
  /** The component's name as pages import it. */
  component: string;
  /** The kit folder it lives in: controls, forms, collections, overlays, layout, display, paper or screen. */
  group: string;
  /** One line on what the component is for. */
  description: string;
  examples: Example[];
}

/** Gallery addresses: one section per component. */
export function anchor(set: ExampleSet): string {
  return `ui-${set.component
    .toLowerCase()
    .replaceAll(/[^a-z0-9]+/g, "-")
    .replaceAll(/^-|-$/g, "")}`;
}
