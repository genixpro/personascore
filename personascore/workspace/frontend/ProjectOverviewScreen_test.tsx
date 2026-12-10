// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The project overview through its route (`/p/:project`): the project's name, website and brief, what stands in
 * for each when it is missing, the next steps with where each leads and how far it has got, and a project that
 * cannot be opened. The API is a fake (api_testing.ts); the project's event stream is left unanswered, as while a
 * connection is being made.
 */
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import type { JobState } from "@/general/frontend/backend_api/types";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { workspaceScreens } from "./screens";
import { project } from "./workspace_testing";

const PERSONAS = "GET /api/projects/proj_1/personas";
const RUNS = "GET /api/projects/proj_1/score-runs";

/** Open the overview of `proj_1`. */
const renderOverview = () => renderScreens(workspaceScreens, "/p/proj_1");

/**
 * A server holding `proj_1` with `personas` personas and one scoring run per given job state. The overview only
 * counts the two lists, so each item carries no more than what it counts by: a persona nothing, a run its state.
 */
function fakeProject(personas: number, runs: JobState[]) {
  return fakeApi({
    "GET /api/projects/proj_1": () => json(project()),
    [PERSONAS]: () =>
      json(
        Array.from({ length: personas }, (_, i) => ({ id: `pers_${i}`, name: `Persona ${i}`, persona_color: "coral" })),
      ),
    [RUNS]: () => json(runs.map((state, i) => ({ id: `run_${i}`, job: { state } }))),
  });
}

/** The next steps as drawn: each one's title, where it links (null for none) and its status word. */
async function nextSteps() {
  const steps = await screen.findByRole("region", { name: "Next steps" });
  // The statuses arrive after the project: wait until the two counted steps show one.
  await waitFor(() =>
    expect(
      within(steps).getAllByText(/added|Scor(ed|ing)|Not started/),
      "each of the three steps shows a status once the counts are in",
    ).toHaveLength(3),
  );
  return within(steps)
    .getAllByRole("listitem")
    .map((li) => {
      const title = within(li).getByText(/^(Add personas|Research|Score your site)$/);
      const status = li.querySelector(".status");
      return [title.textContent, title.closest("a")?.getAttribute("href") ?? null, status?.textContent ?? null];
    });
}

describe("ProjectOverviewScreen", () => {
  it("shows the project's name, its website as a link, and its brief", async () => {
    fakeApi({
      "GET /api/projects/proj_1": () =>
        json(
          project({
            name: "Acme Analytics",
            product: { url: "https://acme.example", brief: "Dashboards for shops.", category: "", alternatives: [] },
          }),
        ),
    });
    await renderOverview();
    expect(
      await screen.findByRole("heading", { name: "Acme Analytics", level: 1 }),
      "the project's name is the page's heading",
    ).toBeTruthy();
    // It leaves the app, so its name says so and a glyph shows it.
    const link = screen.getByRole("link", { name: "https://acme.example, opens in a new tab" });
    expect(link.querySelector("svg")).not.toBeNull();
    expect(link.getAttribute("href"), "the website links to the product").toBe("https://acme.example");
    expect(link.getAttribute("target"), "in a new tab, so the app stays open").toBe("_blank");
    expect(screen.getByText("Dashboards for shops."), "the brief is shown").toBeTruthy();
    expect(document.title, "the browser tab names the project").toContain("Acme Analytics");
  });

  it("says so when the project has no website and no brief", async () => {
    fakeApi({
      "GET /api/projects/proj_1": () =>
        json(project({ product: { url: null, brief: "", category: "", alternatives: [] } })),
    });
    await renderOverview();
    const product = await screen.findByRole("region", { name: "Product" });
    expect(within(product).getByText("Not set"), "a missing website is stated, not left blank").toBeTruthy();
    expect(within(product).getByText("No brief yet."), "a missing brief is stated too").toBeTruthy();
    expect(within(product).queryByRole("link"), "there is no link without an address").toBeNull();
  });

  it("shows an address that is not a web address as text, never as a link", async () => {
    fakeApi({
      "GET /api/projects/proj_1": () =>
        json(project({ product: { url: "javascript:alert(1)", brief: "", category: "", alternatives: [] } })),
    });
    await renderOverview();
    const product = await screen.findByRole("region", { name: "Product" });
    expect(within(product).getByText("javascript:alert(1)"), "the stored value is still shown").toBeTruthy();
    expect(within(product).queryByRole("link"), "but it cannot be followed").toBeNull();
  });

  it("lists the three next steps in order, linking personas and scores to their screens and research to the persona list", async () => {
    fakeProject(0, []);
    await renderOverview();
    expect(await nextSteps(), "a new project has started none of them").toEqual([
      ["Add personas", "/p/proj_1/personas", "Not started"],
      ["Research", "/p/proj_1/personas", "Not started"],
      ["Score your site", "/p/proj_1/scorecards", "Not started"],
    ]);
    const research = within(screen.getByRole("region", { name: "Next steps" })).getAllByRole("listitem")[1];
    expect(research.textContent, "research explains where to start").toContain("Open a persona to research");
  });

  it("says how many personas have been added once there are any", async () => {
    fakeProject(3, []);
    await renderOverview();
    expect((await nextSteps())[0], "the first step is done, with its count").toEqual([
      "Add personas",
      "/p/proj_1/personas",
      "3 added",
    ]);
  });

  it("says how many times the site has been scored, counting only runs that finished", async () => {
    fakeProject(1, ["failed", "done", "done"]);
    await renderOverview();
    expect((await nextSteps())[2], "a failed run scored nothing").toEqual([
      "Score your site",
      "/p/proj_1/scorecards",
      "Scored 2 times",
    ]);
  });

  it("says the site was scored once after its first finished run", async () => {
    fakeProject(1, ["done"]);
    await renderOverview();
    expect((await nextSteps())[2][2], "one run is said in a word").toBe("Scored once");
  });

  it("says scoring is under way while the first run works", async () => {
    fakeProject(1, ["running"]);
    await renderOverview();
    expect((await nextSteps())[2][2], "a run just started is not shown as not started").toBe("Scoring now");
  });

  it("opens the personas screen's address from the first step", async () => {
    fakeProject(0, []);
    const { user, address } = await renderOverview();
    await nextSteps();
    await user.click(screen.getByRole("link", { name: "Add personas" }));
    expect(address(), "the step leads to where it is done").toBe("/p/proj_1/personas");
  });

  it("shows no status for a step whose count could not be loaded, and still links to it", async () => {
    fakeApi({
      "GET /api/projects/proj_1": () => json(project()),
      [PERSONAS]: () => failure(500, "The database is unavailable."),
      [RUNS]: () => json([]),
    });
    await renderOverview();
    const steps = await screen.findByRole("region", { name: "Next steps" });
    await waitFor(() =>
      expect(within(steps).getAllByText("Not started"), "only scoring has a known count").toHaveLength(1),
    );
    const personas = within(steps).getAllByRole("listitem")[0];
    expect(personas.querySelector(".status"), "an unknown count is not passed off as not started").toBeNull();
    expect(within(personas).getByRole("link", { name: "Add personas" }), "the way to the screen stays").toBeTruthy();
    expect(screen.queryByRole("alert"), "the personas screen reports the failure, not the overview").toBeNull();
  });

  it("follows the project's event stream, so changes made elsewhere reach the page", async () => {
    const api = fakeApi({ "GET /api/projects/proj_1": () => json(project()) });
    await renderOverview();
    await waitFor(() =>
      expect(api.sent("GET", "/api/projects/proj_1/events"), "the stream of this project was opened").toHaveLength(1),
    );
  });

  it("shows why a project could not be opened", async () => {
    fakeApi({ "GET /api/projects/proj_1": () => failure(404, "No such project.") });
    await renderOverview();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent, "the server's reason is shown").toContain("No such project.");
    expect(screen.queryByRole("region", { name: "Next steps" }), "nothing of the project is drawn").toBeNull();
  });
});
