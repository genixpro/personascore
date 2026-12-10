// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/** The scoring cart offers catalog packs through the owner's existing checkout. */
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { fakeApi, failure, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { workspaceScreens } from "./screens";

const wallet = {
  balance_credits: "0",
  owner: true,
  packs: [{ id: "small", cents: 500, credits: "50" }],
  history: [],
  confirmed: false,
  free_research: false,
  checkout_mode: "test",
};
const destination = "/p/proj_1/scorecards/card_1?tab=score&tier=premium";
const cart = "/w/workspace_1/billing?" + new URLSearchParams({ cart: "credits", return: destination }).toString();

it("opens the pack cart and submits only the chosen pack for checkout", async () => {
  const server = fakeApi({
    "GET /api/workspaces/workspace_1/billing?purchase=": () => json(wallet),
    "POST /api/workspaces/workspace_1/billing/checkout": () => failure(503, "Checkout unavailable."),
  });
  const { user } = await renderScreens(workspaceScreens, cart);
  expect(await screen.findByRole("heading", { name: "Choose a credit pack" })).toBeTruthy();
  expect(
    within(screen.getByRole("navigation", { name: "Breadcrumb" }))
      .getByRole("link", { name: "Scoring" })
      .getAttribute("href"),
  ).toBe(destination);
  await user.click(await screen.findByRole("button", { name: "Buy pack of 50 credits" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Checkout unavailable.");
  expect(server.sent("POST", "/api/workspaces/workspace_1/billing/checkout")[0]?.body).toMatchObject({ pack: "small" });
});

it.each([
  "/p/sample/scorecards?panel=1&card=card_2&card=card_1&tier=premium&url=https%3A%2F%2Fexample.com",
  "/p/sample/scorecards/buyer-readiness@v2?tab=score&source=document&document=evd_1",
])("keeps the complete scoring destination from the cart and after checkout: %s", async (scoring) => {
  fakeApi({ "GET /api/workspaces/workspace_1/billing?purchase=": () => json(wallet) });
  const billing = "/w/workspace_1/billing";
  const { unmount } = await renderScreens(
    workspaceScreens,
    billing + "?" + new URLSearchParams({ cart: "credits", return: scoring }).toString(),
  );
  expect((await screen.findByRole("link", { name: "Scoring" })).getAttribute("href")).toBe(scoring);
  unmount();

  const storageKey = "scoring-return:workspace_1";
  sessionStorage.setItem(storageKey, scoring);
  try {
    const { user, address } = await renderScreens(workspaceScreens, billing);
    await screen.findByRole("heading", { name: "Balance" });
    const link = screen.getByRole("link", { name: "Scoring" });
    expect(link.getAttribute("href")).toBe(scoring);
    await user.click(link);
    await waitFor(() => expect(address()).toBe(scoring));
    expect(sessionStorage.getItem(storageKey)).toBeNull();
  } finally {
    sessionStorage.removeItem(storageKey);
  }
});

it.each(["//example.com/p/sample/scorecards?panel=1", "/p/sample/scorecards?panel=0"])(
  "falls back to projects when the cart return is outside scoring: %s",
  async (invalidReturn) => {
    fakeApi({ "GET /api/workspaces/workspace_1/billing?purchase=": () => json(wallet) });
    await renderScreens(
      workspaceScreens,
      "/w/workspace_1/billing?" + new URLSearchParams({ cart: "credits", return: invalidReturn }).toString(),
    );
    const trail = within(await screen.findByRole("navigation", { name: "Breadcrumb" }));
    expect(trail.getByRole("link", { name: "Projects" }).getAttribute("href")).toBe("/w/workspace_1");
    expect(trail.queryByRole("link", { name: "Scoring" })).toBeNull();
  },
);

it("explains who can purchase when a member reaches the cart", async () => {
  fakeApi({ "GET /api/workspaces/workspace_1/billing?purchase=": () => json({ ...wallet, owner: false }) });
  await renderScreens(workspaceScreens, cart);
  expect(await screen.findByText("Ask a workspace owner to buy credits.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Buy pack/ })).toBeNull();
});

it("labels test purchases and presents live packs without a test label", async () => {
  fakeApi({ "GET /api/workspaces/workspace_1/billing?purchase=": () => json({ ...wallet, checkout_mode: "live" }) });
  await renderScreens(workspaceScreens, cart);
  expect(await screen.findByRole("button", { name: "Buy pack of 50 credits" })).toBeTruthy();
  expect(screen.queryByText(/Test purchases only/)).toBeNull();
});

it("shows a complimentary grant and the workspace balance when Checkout is disabled", async () => {
  const history = [
    {
      sequence: 2,
      kind: "grant",
      created_at: "2026-03-02T09:00:00Z",
      credit_change: "40",
      settled: true,
      starter: false,
    },
    {
      sequence: 1,
      kind: "grant",
      created_at: "2026-03-01T09:00:00Z",
      credit_change: "8",
      settled: true,
      starter: true,
    },
  ];
  fakeApi({
    "GET /api/workspaces/workspace_1/billing?purchase=": () =>
      json({ ...wallet, checkout_mode: "disabled", balance_credits: "48", history }),
  });
  await renderScreens(workspaceScreens, "/w/workspace_1/billing");
  expect((await screen.findByText("Credits granted")).closest("tr")?.textContent).toContain("+40");
  expect(screen.getByText("Starter credits")).toBeTruthy();
  expect(screen.getByText("48")).toBeTruthy();
  expect(screen.getByText("Score purchases are unavailable.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Buy pack/ })).toBeNull();
});

it("shows each job once in the history, named, with its project and net cost", async () => {
  const history = [
    {
      sequence: 2,
      kind: "job",
      created_at: "2026-03-07T09:00:00Z",
      credit_change: "-1",
      settled: true,
      returned_credits: "3",
      free: false,
      job_id: "job_1",
      action: "score",
      subject: "https://acme.example",
      project_id: "proj_1",
      project_name: "Acme onboarding",
    },
    { sequence: 1, kind: "grant", created_at: "2026-03-01T09:00:00Z", credit_change: "8", settled: true },
  ];
  fakeApi({ "GET /api/workspaces/workspace_1/billing?purchase=": () => json({ ...wallet, history }) });
  await renderScreens(workspaceScreens, "/w/workspace_1/billing");
  const scored = await screen.findByText("Scored https://acme.example");
  expect(scored.closest("tr")?.textContent).toContain("Used 1, 3 returned unused");
  expect(screen.getByRole("link", { name: "Acme onboarding" }).getAttribute("href")).toBe("/p/proj_1");
  expect(screen.getAllByRole("row")).toHaveLength(3);
  expect(scored.closest("tr")?.textContent).toContain("−1");
});

it("keeps the screen's title when the wallet cannot be loaded", async () => {
  fakeApi({ "GET /api/workspaces/workspace_1/billing?purchase=": () => failure(403, "You no longer have access.") });
  await renderScreens(workspaceScreens, "/w/workspace_1/billing");
  expect(await screen.findByText("Billing could not be loaded")).toBeTruthy();
  expect(screen.getByRole("heading", { level: 1, name: "Workspace billing" })).toBeTruthy();
});

it("explains operator-funded model usage in an unmetered workspace", async () => {
  fakeApi({
    "GET /api/workspaces/workspace_1/billing?purchase=": () => json({ ...wallet, billing_mode: "unmetered" }),
  });
  await renderScreens(workspaceScreens, "/w/workspace_1/billing");
  expect(await screen.findByText("This installation uses your configured provider.")).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Buy credits" })).toBeNull();
});
