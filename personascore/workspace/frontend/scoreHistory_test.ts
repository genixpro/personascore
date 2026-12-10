// @module-tag unit
/** Each score history row says, in words, what happened and what it cost. */
import { expect, it } from "vitest";
import { activityTitle, activityDetail, signedScores } from "./scoreHistory";

const job = {
  sequence: 4,
  kind: "job" as const,
  created_at: "2026-03-07T09:00:00Z",
  scores: -1,
  settled: true,
  returned: 3,
  free: false,
  job_id: "job_1",
  action: "score" as const,
  subject: "https://acme.example",
  project_id: "proj_1",
  project_name: "Acme",
};

it("names what a job did and what it was done to", () => {
  expect(activityTitle(job)).toBe("Scored https://acme.example");
  expect(activityTitle({ ...job, action: "research", subject: "Procurement manager" })).toBe(
    "Researched Procurement manager",
  );
  expect(activityTitle({ ...job, action: "research", subject: null })).toBe("Persona research");
  expect(activityTitle({ ...job, action: "optimize", subject: null })).toBe("Improvement run");
  expect(activityTitle({ ...job, kind: "grant", job_id: null, action: null })).toBe("Starter scores");
  expect(activityTitle({ ...job, kind: "purchase", job_id: null, action: null })).toBe("Score pack bought");
});

it("explains a job's cost: running holds, finished returns, free research", () => {
  expect(activityDetail(job)).toBe("Used 1, 3 returned unused");
  expect(activityDetail({ ...job, returned: 0 })).toBe("Used 1");
  expect(activityDetail({ ...job, settled: false, scores: -4, returned: 0 })).toBe("Running, holding 4 scores");
  expect(activityDetail({ ...job, free: true, scores: 0, returned: 0 })).toBe("Free research");
  expect(activityDetail({ ...job, scores: 0, returned: 4 })).toBe("Nothing delivered, 4 returned");
  expect(activityDetail({ ...job, kind: "purchase", scores: 100 })).toBeNull();
});

it("signs score changes with a true minus sign", () => {
  expect([signedScores(100), signedScores(-3), signedScores(0)]).toEqual(["+100", "−3", "0"]);
});
