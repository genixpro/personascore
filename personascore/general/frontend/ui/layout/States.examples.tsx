import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Stack } from "./Layout";
import { Empty, ErrorState, Loading } from "./States";

export default {
  component: "Loading, ErrorState, Empty",
  group: "layout",
  description: "The three states every screen builds separately. Each says what happened and what to do.",
  examples: [
    {
      name: "Loading",
      render: () => (
        <Stack gap="sm">
          <Loading layout="grid" label="Loading personas" />
          <Loading layout="list" label="Loading scores" />
          <Loading layout="detail" label="Loading the persona" />
          <Loading compact label="Loading committees" />
        </Stack>
      ),
    },
    {
      name: "Error",
      render: () => (
        <Stack gap="sm">
          <ErrorState
            title="Personas could not be loaded"
            error={new Error("The server did not answer.")}
            onRetry={() => {}}
          />
          <ErrorState compact title="The research status could not be refreshed" error={new Error("Network error.")} />
          <ErrorState compact announce={false} title="2 items could not be processed after several attempts">
            <p>Upload a corrected file, or re-check to try again.</p>
          </ErrorState>
        </Stack>
      ),
    },
    {
      name: "Empty",
      render: () => (
        <Empty title="No projects yet" action={<Button variant="pri">New project</Button>}>
          Create a project, then add its personas.
        </Empty>
      ),
    },
  ],
} satisfies ExampleSet;
