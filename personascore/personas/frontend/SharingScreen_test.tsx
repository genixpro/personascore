// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { personasScreens } from "./screens";

const PATH = "/api/projects/proj_1/personas/per_1/sharing";
const SHARING = {
  preview: {
    id: "",
    snapshot_version: "revision",
    name: "Purchasing agent",
    publisher: "",
    origin: "community",
    buying_role: "gatekeeper",
    description: "Compares suppliers.",
    segment: "Procurement",
    researched_at: null,
    research: null,
  },
  share_token: "link_example",
  listing_id: null,
  pending: null,
  reason: "",
};

describe("SharingScreen", () => {
  it("removes a revoked link immediately even when refreshing sharing details fails", async () => {
    let revoked = false;
    const api = fakeApi({
      [`GET ${PATH}`]: () => (revoked ? failure(503, "Sharing temporarily unavailable.") : json(SHARING)),
      [`DELETE ${PATH}/link`]: () => {
        revoked = true;
        return new Response(null, { status: 204 });
      },
    });
    const { user } = await renderScreens(personasScreens, "/p/proj_1/personas/per_1/share");
    await user.click(await screen.findByRole("button", { name: "Revoke link" }));
    expect(await screen.findByText("No unlisted link")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Open unlisted link" })).toBeNull();
    expect(screen.queryByRole("textbox", { name: "Unlisted URL" })).toBeNull();
    expect((await screen.findByRole("alert")).textContent).toContain("Could not refresh");
    expect(api.sent("DELETE", `${PATH}/link`)).toHaveLength(1);
  });

  it("offers to retry loading sharing details after an outage", async () => {
    let offline = true;
    fakeApi({
      [`GET ${PATH}`]: () => (offline ? failure(503, "Sharing temporarily unavailable.") : json(SHARING)),
    });
    const { user } = await renderScreens(personasScreens, "/p/proj_1/personas/per_1/share");
    await screen.findByRole("alert");
    offline = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Share Purchasing agent" })).toBeTruthy();
  });
});
