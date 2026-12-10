import type { ExampleSet } from "@/general/frontend/ui/gallery/examples";
import { JobProgress } from "./JobProgress";

export default {
  component: "JobProgress",
  group: "display",
  description: "What long-running work is doing and how far it has got. The screen passes the words for its work.",
  examples: [
    {
      name: "Running",
      note: "The stage is the server's own words; the step is the one after those finished.",
      render: () => (
        <JobProgress
          job={{ state: "running", stage: "Checking the sources", done: 1, total: 2 }}
          title="Research in progress"
          barLabel="Research progress"
          queuedStage="The research is in the queue."
          note="You can leave this page: the research carries on, and what it finds will be here."
        />
      ),
    },
    {
      name: "Queued",
      note: "A job that has not started says what it is waiting for and how much there is to do.",
      render: () => (
        <JobProgress
          job={{ state: "queued", stage: "", done: 0, total: 4 }}
          title="Scoring in progress"
          barLabel="Scoring progress"
          queuedStage="The run is in the queue."
          note="You can leave this page: the run carries on, and its result will be here."
        />
      ),
    },
  ],
} satisfies ExampleSet;
