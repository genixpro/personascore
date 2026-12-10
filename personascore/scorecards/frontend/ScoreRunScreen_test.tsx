// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * One scoring run through its route (`/p/:project/scores/:run`), in each state a run can be in: queued and
 * running (progress), failed (the reason, plus anything already graded) and done (the panel's score, blockers,
 * every persona's evidence and the capture, whose PDF opens in a new tab). The API is a fake (api_testing.ts);
 * the project's event stream is left unanswered, so the screen falls back to asking again.
 */
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { failure, fakeApi, json, type ApiCall } from "@/general/frontend/backend_api/api_testing";
import type { ScoreRunDetailOut } from "@/general/frontend/backend_api/types";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { capture, evaluation, job, runCard, scoreRunDetail, stubCaptureTab } from "./scorecards_testing";
import { scorecardsScreens } from "./screens";

const RUN = "GET /api/projects/proj_1/score-runs/run_1";
const PDF = "GET /api/projects/proj_1/scoring-evidence/evd_1/pdf";
const COVER = "GET /api/projects/proj_1/score-runs/run_1/cover";
const pdfAnswer = () => new Response(new Blob(["%PDF-1.7"]), { headers: { "Content-Type": "application/pdf" } });

/** Open `run_1` of `proj_1`, which the fake server answers with `run`. */
async function renderRun(run: ScoreRunDetailOut, routes: Record<string, (call: ApiCall) => Response> = {}) {
  const api = fakeApi({ [RUN]: () => json(run), ...routes });
  const rendered = await renderScreens(scorecardsScreens, "/p/proj_1/scores/run_1");
  // The page's heading is the run's page: wait for it, so each test starts from a drawn run.
  await screen.findByRole("heading", { level: 1 });
  return { ...rendered, api };
}

/** The sheet's headline box: its caption and what is filled in, as one line of text. */
const headline = () =>
  within(screen.getByRole("article", { name: "Scorecard" })).getByText("Score", {
    selector: ".p-sheet-box > :first-child",
  }).parentElement?.textContent ?? "";

/** A run that is grading its second of two personas: four steps, two finished, one evaluation in. */
const running = (overrides: Partial<ScoreRunDetailOut> = {}) =>
  scoreRunDetail({
    job: job({ state: "running", stage: "Grading as CFO", done: 2, total: 4, cost_usd: 0.01, finished_at: null }),
    evaluation_summaries: [runCard({ score: null, low: null, high: null })],
    ...overrides,
  });

afterEach(() => vi.useRealTimers());

describe("ScoreRunScreen while the run works", () => {
  it("shows the stage, the step it is on and a progress bar", async () => {
    await renderRun(running());
    const bar = screen.getByRole<HTMLProgressElement>("progressbar", { name: "Scoring progress" });
    expect([bar.value, bar.max], "two of four steps are finished").toEqual([2, 4]);
    const progress = screen.getByRole("region", { name: "Scoring in progress" });
    expect(within(progress).getByRole("status").textContent, "the stage is said in the server's words").toBe(
      "Grading as CFO",
    );
    expect(screen.getByText(/Step 3 of 4\./), "the step being worked on follows those finished").toBeTruthy();
    expect(screen.getByText("Running"), "the state is named in the header").toBeTruthy();
    expect(screen.queryByRole("region", { name: "Panel score" }), "there is no panel score yet").toBeNull();
  });

  it("says a queued run is waiting to start", async () => {
    await renderRun(
      running({ job: job({ state: "queued", stage: "", done: 0, total: 4, started_at: null }), evaluations: [] }),
    );
    const progress = screen.getByRole("region", { name: "Waiting to start" });
    expect(within(progress).getByRole("status").textContent, "with words in place of a stage").toBe(
      "The run is in the queue.",
    );
    expect(screen.getByRole<HTMLProgressElement>("progressbar").value, "and an empty bar").toBe(0);
    expect(screen.getByText(/4 steps to go\./), "and how much there is to do").toBeTruthy();
  });

  it("shows a card result as soon as it is evaluated", async () => {
    await renderRun(
      running({
        evaluation_summaries: [
          runCard(),
          runCard({ scorecard_revision_id: "card_2", name: "Accessibility", score: null }),
        ],
      }),
    );
    expect(screen.getByRole("button", { name: /Pricing page/ })).toBeTruthy();
    expect(screen.getByText("Awaiting score")).toBeTruthy();
    expect(screen.getByRole("progressbar")).toBeTruthy();
  });

  it("counts a visible score before its run summary arrives", async () => {
    await renderRun(
      running({ evaluations: [evaluation({ score: 65, agreement: { samples: 3, level: 2, sd: 3.24 } })] }),
    );
    expect(screen.queryByText(/grading agreement/i)).toBeNull();
    expect(screen.queryByText(/standard deviation/i)).toBeNull();
    expect(
      screen.getByRole("article", { name: "Scorecard" }).querySelector<SVGElement>('[data-measure="confidence"]')
        ?.dataset.level,
    ).toBe("2");
    expect(headline(), "the evaluation's total is the headline").toMatch(/65/);
    expect(screen.queryByText("Awaiting score"), "so the card no longer waits").toBeNull();
  });

  it("shows a real zero after one grading, with no agreement diamond", async () => {
    await renderRun(
      scoreRunDetail({
        evaluations: [evaluation({ score: 0, low: 0, high: 0, repeats: 1 })],
        evaluation_summaries: [runCard({ score: 0, low: 0, high: 0 })],
      }),
    );
    expect(screen.queryByText(/judged once/i)).toBeNull();
    const box = screen.getByText("Score", { selector: ".p-sheet-box > :first-child" }).parentElement;
    expect(box?.querySelector<SVGElement>('[data-measure="score"]')?.dataset.level).toBe("0");
    expect(box?.querySelector('[data-measure="confidence"]')).toBeNull();
  });

  it("follows the project's event stream for its progress", async () => {
    const { api } = await renderRun(running());
    await waitFor(() =>
      expect(api.sent("GET", "/api/projects/proj_1/events"), "the stream of this project was opened").toHaveLength(1),
    );
  });

  it("asks again every few seconds while the stream is not working, and shows the result when the run ends", async () => {
    // Time is faked but still passes, so the screen's own waits (and the test's) run as usual.
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let answers = 0;
    const { api } = await renderRun(running(), {
      [RUN]: () => json(++answers === 1 ? running() : scoreRunDetail()),
    });
    expect(api.sent("GET", "/api/projects/proj_1/score-runs/run_1"), "asked once on opening").toHaveLength(1);
    await vi.advanceTimersByTimeAsync(3100);
    await waitFor(() => expect(headline(), "the finished run's score is in").toMatch(/65/));
    expect(screen.queryByRole("progressbar"), "and the progress bar is gone").toBeNull();
    await vi.advanceTimersByTimeAsync(10_000);
    expect(
      api.sent("GET", "/api/projects/proj_1/score-runs/run_1"),
      "a finished run never changes, so it is not asked for again",
    ).toHaveLength(2);
  });
});

describe("ScoreRunScreen for a run that failed", () => {
  const failed = (overrides: Partial<ScoreRunDetailOut> = {}) =>
    scoreRunDetail({
      job: job({ state: "failed", done: 1, error: "The model could not be reached. Try again in a few minutes." }),
      evaluation_summaries: [],
      ...overrides,
    });

  it("shows the job's error as an alert, with no progress bar", async () => {
    await renderRun(failed({ evaluations: [] }));
    const alert = screen.getByRole("alert");
    expect(alert.textContent, "the reason is given in the server's words").toContain(
      "The model could not be reached. Try again in a few minutes.",
    );
    expect(screen.queryByRole("progressbar"), "a failed run is not in progress").toBeNull();
    expect(screen.getByText("Failed"), "the state is named in the header").toBeTruthy();
  });

  it("still shows what was graded before the failure", async () => {
    await renderRun(
      failed({ evaluation_summaries: [runCard()], evaluations: [evaluation({ scorecard_revision_id: "card_1" })] }),
    );
    expect(screen.getByRole("alert"), "the failure is reported").toBeTruthy();
    expect(
      within(screen.getByRole("article", { name: "Scorecard" })).getAllByRole("listitem"),
      "and the persona graded before it keeps its findings",
    ).toHaveLength(2);
  });

  it("names why the page could not be captured, and offers no capture to open", async () => {
    await renderRun(
      failed({
        job: job({ state: "failed", error: "The site's robots.txt does not allow this page to be read." }),
        evidence: capture({ outcome: "refused_by_robots", detail: "robots.txt disallows /pricing", page_count: 0 }),
        evaluations: [],
      }),
    );
    expect(screen.getByRole("alert").textContent, "the run's reason").toContain("robots.txt does not allow");
    const section = screen.getByRole("region", { name: "Web capture" });
    expect(section.textContent, "the capture's own detail").toContain("robots.txt disallows /pricing");
    expect(within(section).queryByRole("button"), "there is no PDF, so no button").toBeNull();
  });
});

describe("ScoreRunScreen for a finished run", () => {
  it("names the page in its heading and the browser tab", async () => {
    await renderRun(
      scoreRunDetail({ scoring_input: { kind: "web", url: "https://acme.example/pricing", viewport: "desktop" } }),
    );
    expect(
      screen.getByRole("heading", { level: 1, name: "acme.example/pricing" }),
      "the page scored heads the screen, without its scheme",
    ).toBeTruthy();
    expect(document.title, "and names the browser tab").toContain("acme.example/pricing · Scoring run");
    expect(
      within(screen.getByRole("navigation", { name: "Breadcrumb" }))
        .getByRole("link", { name: "Pricing page" })
        .getAttribute("href"),
      "with the way back to the history of the card it was graded with",
    ).toBe("/p/proj_1/scorecards/card_1?tab=history");
  });

  it("heads one scorecard's result with its name and score, and lists its criteria without a row to open", async () => {
    await renderRun(scoreRunDetail());
    const sheet = within(screen.getByRole("article", { name: "Scorecard" }));
    expect(sheet.getByRole("heading", { level: 2, name: "Pricing page" }), "headed by the scorecard").toBeTruthy();
    expect(headline(), "its dial, score and range are the one framed figure").toMatch(/^ScoreScore 65.*Range/);
    expect(sheet.queryByRole("button", { name: /Pricing page/ }), "one scorecard is not a row to open").toBeNull();
    expect(sheet.getAllByRole("listitem"), "its criteria are simply listed").toHaveLength(2);
    expect(sheet.getByRole("link", { name: "View scorecard used · revision 1" }).getAttribute("href")).toBe(
      "/p/proj_1/scorecards/card_1",
    );
  });

  it("keeps what the header already says off the sheet, except on paper", async () => {
    await renderRun(scoreRunDetail());
    const sheet = within(screen.getByRole("article", { name: "Scorecard" }));
    // The screen's header names the page, the viewport and the time. A printed sheet is alone on the paper, so it
    // carries them too, and who scored it.
    expect(sheet.getByText(/acme\.example · Desktop screen/).closest(".print-only")).not.toBeNull();
    expect(sheet.getByText("Scored by Persona Score").closest(".print-only")).not.toBeNull();
    expect(sheet.queryByText(/scorecard scored/), "a count of one says nothing").toBeNull();
  });

  it("sets the capture beside the result, after it, with a preview of the captured page", async () => {
    stubCaptureTab();
    const { api } = await renderRun(scoreRunDetail({ has_cover: true }), {
      [COVER]: () => new Response(new Blob(["webp"])),
    });
    const result = screen.getByRole("article", { name: "Scorecard" });
    const beside = screen.getByRole("region", { name: "Web capture" });
    expect(beside.closest<HTMLElement>(".l-columns")?.dataset.layout, "a rail at the end of the row").toBe("rail");
    expect(
      result.compareDocumentPosition(beside) & Node.DOCUMENT_POSITION_FOLLOWING,
      "read and reached after the result, also when the two stack on a phone",
    ).toBeTruthy();
    await waitFor(() => expect(api.sent("GET", "/api/projects/proj_1/score-runs/run_1/cover")).toHaveLength(1));
  });

  it("leaves no empty frame when the preview cannot be loaded", async () => {
    const { api, container } = await renderRun(scoreRunDetail({ has_cover: true }), {
      [COVER]: () => failure(404, "This run has no cover."),
    });
    await waitFor(() => expect(api.sent("GET", "/api/projects/proj_1/score-runs/run_1/cover")).toHaveLength(1));
    await waitFor(() => expect(container.querySelector(".run-cover"), "the frame goes with its picture").toBeNull());
    expect(screen.getByRole("region", { name: "Web capture" }).textContent, "the facts stay").toContain("Frames");
  });

  it("asks for no preview of a run that has none", async () => {
    const { api } = await renderRun(scoreRunDetail());
    expect(screen.getByRole("region", { name: "Web capture" })).toBeTruthy();
    expect(api.sent("GET", "/api/projects/proj_1/score-runs/run_1/cover")).toHaveLength(0);
  });

  it("goes back to Scoring from a run graded without a card", async () => {
    await renderRun(
      scoreRunDetail({ evaluation_summaries: [runCard(), runCard({ scorecard_revision_id: "card_2" })] }),
    );
    expect(
      within(screen.getByRole("navigation", { name: "Breadcrumb" }))
        .getByRole("link", { name: "Scoring" })
        .getAttribute("href"),
    ).toBe("/p/proj_1/scorecards");
  });

  it("shows independent results and keeps the failed card's reason with that card", async () => {
    const { user } = await renderRun(
      scoreRunDetail({
        evaluation_summaries: [
          runCard({ name: "Buying readiness" }),
          runCard({
            scorecard_revision_id: "card_2",
            name: "First impression",
            score: null,
            error: "No usable grades.",
          }),
        ],
      }),
    );
    expect(screen.getByText("1 of 2 scorecards scored")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Buying readiness.*65/ })).toBeTruthy();
    await user.click(screen.getByRole("button", { name: /First impression.*No score/ }));
    expect(screen.getByText("No usable grades.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Start an improvement" })).toBeNull();
  });

  it("shows the capture's facts: the address that answered and how many frames it holds", async () => {
    await renderRun(scoreRunDetail({ evidence: capture({ page_count: 3 }) }));
    const section = screen.getByRole("region", { name: "Web capture" });
    expect(section.textContent, "the address after redirects").toContain("https://www.acme.example/");
    expect(within(section).getByText("Frames").nextElementSibling?.textContent, "the number of frames").toBe("3");
    expect(section.textContent, "a capture that holds the whole page says nothing about sampling").not.toContain(
      "sampled",
    );
  });

  it("notes that a long page was sampled along its length when frames were left out", async () => {
    await renderRun(
      scoreRunDetail({
        evidence: capture({ page_count: 8, web_capture: { ...capture().web_capture!, frames_skipped: 5 } }),
      }),
    );
    expect(
      screen.getByRole("region", { name: "Web capture" }).textContent,
      "the reader is told the evidence comes from samples of the page",
    ).toContain("it was sampled along its length: 5 scroll positions between the frames were left out.");
  });

  it("opens the capture's PDF in a new tab when Open capture is pressed", async () => {
    const browser = stubCaptureTab();
    const { user, api } = await renderRun(scoreRunDetail(), { [PDF]: pdfAnswer });
    await user.click(screen.getByRole("button", { name: "Open evidence PDF" }));
    await waitFor(() =>
      expect(
        browser.tab.location.replace,
        "the new tab shows the PDF from its first page",
      ).toHaveBeenCalledExactlyOnceWith("blob:capture-1#page=1"),
    );
    expect(
      api.sent("GET", "/api/projects/proj_1/scoring-evidence/evd_1/pdf"),
      "the PDF was fetched through the API, which signs the request in",
    ).toHaveLength(1);
  });

  it("opens the capture at the page a criterion's evidence was seen on", async () => {
    const browser = stubCaptureTab();
    const { user } = await renderRun(scoreRunDetail(), { [PDF]: pdfAnswer });
    await user.click(screen.getByRole("button", { name: "Open evidence PDF at page 3" }));
    await waitFor(() =>
      expect(browser.tab.location.replace, "the PDF opens at that page").toHaveBeenCalledExactlyOnceWith(
        "blob:capture-1#page=3",
      ),
    );
  });

  it("says why the capture could not be opened", async () => {
    stubCaptureTab();
    const { user } = await renderRun(scoreRunDetail(), { [PDF]: () => failure(404, "That capture was not found.") });
    await user.click(screen.getByRole("button", { name: "Open evidence PDF" }));
    expect((await screen.findByRole("alert")).textContent, "the server's reason is shown by the button").toBe(
      "That capture was not found.",
    );
  });

  it("mentions the run's estimated cost, and says nothing when there was none", async () => {
    const first = await renderRun(scoreRunDetail({ job: job({ cost_usd: 0.034 }) }));
    expect(
      screen.getByText("Estimated cost of this run's model calls: $0.03"),
      "the cost is stated to the cent",
    ).toBeTruthy();
    first.unmount();
    await renderRun(scoreRunDetail({ job: job({ cost_usd: 0 }) }));
    expect(screen.queryByText(/Estimated cost/), "no cost, no line").toBeNull();
  });
});

describe("ScoreRunScreen for a run that cannot be opened", () => {
  it("shows why", async () => {
    fakeApi({ [RUN]: () => failure(404, "That scoring run was not found.") });
    await renderScreens(scorecardsScreens, "/p/proj_1/scores/run_1");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent, "the server's reason is shown").toContain("That scoring run was not found.");
    expect(screen.queryByRole("region"), "nothing of a run is drawn").toBeNull();
  });
});

it("shows the improvement a teammate started from a directly opened score", async () => {
  await renderRun(scoreRunDetail(), {
    "GET /api/projects/proj_1/improvements": () =>
      json([
        { id: "imp_pricing", mode: "human", name: "Clarify pricing", starting_version_id: "run_1", decision: null },
      ]),
  });
  expect((await screen.findByRole("link", { name: "Clarify pricing" })).getAttribute("href")).toBe(
    "/p/proj_1/improve/imp_pricing",
  );
});

it("prints a finished result from the scoring run", async () => {
  const print = vi.spyOn(window, "print").mockImplementation(() => {});
  const { user } = await renderRun(scoreRunDetail());
  await user.click(screen.getByRole("button", { name: "Print scorecard" }));
  expect(print).toHaveBeenCalledOnce();
});

it("reopens the run when its read is retried", async () => {
  let attempts = 0;
  fakeApi({ [RUN]: () => (++attempts === 1 ? failure(500, "Temporarily unavailable.") : json(scoreRunDetail())) });
  const { user } = await renderScreens(scorecardsScreens, "/p/proj_1/scores/run_1");
  await screen.findByText("Temporarily unavailable.");
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("article", { name: "Scorecard" })).toBeTruthy();
});

it("downloads the private native original and reports retrieval failures", async () => {
  const preview = stubCaptureTab();
  const clicked = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  let count = 0;
  try {
    const draft = scoreRunDetail({
      scoring_input: { kind: "document", document_id: "doc_1", filename: "Pricing.docx" },
      evidence: capture({ document_id: "doc_1", web_capture: null }),
    });
    const { user } = await renderRun(draft, {
      "GET /api/projects/proj_1/documents/doc_1/original": () =>
        ++count === 1 ? failure(503, "Unavailable.") : new Response(new Blob(["original"])),
    });
    const button = await screen.findByRole("button", { name: "Download original" });
    await user.click(button);
    expect(await screen.findByText("Unavailable.")).toBeTruthy();
    await user.click(button);
    await waitFor(() => expect(clicked).toHaveBeenCalledOnce());
    expect(preview.create).toHaveBeenCalledOnce();
  } finally {
    clicked.mockRestore();
  }
});
