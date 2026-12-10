// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The wizard's AI writes path through its routes (`/p/:project/improve/new/:step`): a ready-made format taken as it
 * is, a format built from nothing, the founder's own version typed in, the price shown before anything starts, and
 * what each step refuses to go on without. The API is a fake that records what was sent. The You revise path is in
 * HumanImprovement_test.tsx.
 */
import { screen, waitFor } from "@testing-library/react";
import { Link } from "react-router";
import { afterEach, describe, expect, it } from "vitest";
import { failure, fakeApi, json } from "@/general/frontend/backend_api/api_testing";
import { renderScreens } from "@/general/frontend/navigation/screen_testing";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { cardListing } from "@/scorecards/frontend/scorecards_testing";
import { draftKey, ImprovementWizard, type Draft } from "./ImprovementWizard";
import { finished, HERO_FIELDS, improvement, quote, templates } from "./improvements_testing";
import { toEditable } from "./fields";
import { improvementsScreens } from "./screens";

const ROOT = "/api/projects/proj_1";
const WIZARD = "/p/proj_1/improve/new";

/** The answers every step reads; a test adds the ones it is about. */
function routes(extra: Parameters<typeof fakeApi>[0] = {}) {
  return fakeApi({
    [`GET ${ROOT}/content-formats/templates`]: () => json(templates()),
    [`GET ${ROOT}/content-formats`]: () => json([]),
    [`GET ${ROOT}/scorecards`]: () =>
      json([
        cardListing({ scorecard_revision_id: "card_1", name: "First impression" }),
        cardListing({ scorecard_revision_id: "card_old", archived: true }),
      ]),
    ...extra,
  });
}

/** Open the wizard with AI writes already chosen in the first step, unless a test chose otherwise. */
async function open(address = `${WIZARD}/format`) {
  if (!sessionStorage.getItem(draftKey("proj_1"))) sessionStorage.setItem(draftKey("proj_1"), '{"mode":"ai"}');
  const rendered = await renderScreens(improvementsScreens, address);
  await screen.findByRole("navigation", { name: "Start an improvement steps" });
  return rendered;
}
type User = Awaited<ReturnType<typeof open>>["user"];
const next = () => screen.getByRole("button", { name: "Next" });
const disabled = (e: HTMLElement) => e.hasAttribute("disabled") || e.getAttribute("aria-disabled") === "true";
/** Put text into a field as a founder pasting it would: typing re-renders the wizard per key, too slow for CI. */
async function fill(user: User, name: RegExp | string, text: string) {
  await user.click(screen.getByRole("textbox", { name }));
  await user.paste(text);
}
const draft = () => JSON.parse(sessionStorage.getItem(draftKey("proj_1")) ?? "{}") as Draft;

afterEach(() => sessionStorage.clear());

describe("ImprovementWizard, AI writes", () => {
  it("asks who will make the new versions before anything else, and goes on to what AI writes", async () => {
    routes();
    sessionStorage.setItem(draftKey("proj_1"), "{}");
    const { user, address } = await open(`${WIZARD}/format`);
    expect(address(), "a later step waits for the first").toBe(`${WIZARD}/who`);
    expect(disabled(next())).toBe(true);
    await user.click(screen.getByRole("radio", { name: /AI writes/ }));
    await user.click(next());
    expect(address()).toBe(`${WIZARD}/format`);
    const strip = screen.getByRole("navigation", { name: "Start an improvement steps" }).textContent ?? "";
    expect(strip, "AI writes has its own steps after the first").toMatch(/Who.*What.*Fields.*Goal.*Scorecards/);
  });

  it("takes a ready-made format as it is, scores the founder's version too, and starts at the price shown", async () => {
    const api = routes({
      [`POST ${ROOT}/improvements/ai/quote`]: () => json(quote({ maximum_credits: "20", gradings: 20 })),
      [`POST ${ROOT}/improvements/ai`]: () => json(improvement({ id: "imp_new" }), 201),
      [`GET ${ROOT}/improvements/imp_new`]: () => json(finished({ id: "imp_new" })),
    });
    const { user, address } = await open();
    expect(disabled(next())).toBe(true);
    await user.click(await screen.findByRole("radio", { name: "Hero" }));
    await user.click(next());

    // The fields arrive filled in, so a founder who agrees with them only reads this step: a list, and no questions.
    expect(address()).toBe(`${WIZARD}/fields`);
    expect(screen.getByText("Up to 60 characters.")).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: "What is this field called?" })).toBeNull();
    expect(screen.queryByText(/^Still needed/), "nothing is missing").toBeNull();
    expect(screen.getByText(/These lengths are our suggestion\./)).toBeTruthy();
    await user.click(next());
    expect(address()).toBe(`${WIZARD}/goal`);
    expect(api.sent("POST", `${ROOT}/content-formats/check`), "fields not edited need no check").toHaveLength(0);

    // The improvement is named after what it improves until the founder says otherwise.
    expect(screen.getByRole<HTMLInputElement>("textbox", { name: /^Name this improvement/ }).value).toBe("Hero");
    await fill(user, /^What should it achieve/, "Make a head of product read on.");
    await user.click(screen.getByRole("checkbox", { name: "Score my current version too" }));
    await fill(user, "Headline", "Analytics for shops");
    await fill(user, "Subheadline", "See your numbers.");
    await user.click(next());

    expect(address()).toBe(`${WIZARD}/scorecards`);
    expect(screen.queryByRole("checkbox", { name: "Pricing page" }), "an archived card is not offered").toBeNull();
    expect(screen.getByText("Choose at least one scorecard.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "See the price" })).toBeNull();
    await user.click(screen.getByRole("checkbox", { name: "First impression" }));
    await user.click(screen.getByRole("button", { name: "See the price" }));
    expect(
      await screen.findByText(
        /Up to 20 credits: 15 new versions and your version over 3 rounds, each judged with 1 scorecard, then the best judged once more/,
      ),
    ).toBeTruthy();
    expect(api.sent("POST", `${ROOT}/improvements/ai/quote`)[0]?.body).toEqual({
      scorecard_revision_ids: ["card_1"],
      size: "standard",
      has_starting: true,
    });
    await user.click(screen.getByRole("button", { name: "Start · up to 20 credits" }));
    await waitFor(() => expect(address()).toBe("/p/proj_1/improve/imp_new"));
    const [sent] = api.sent("POST", `${ROOT}/improvements/ai`);
    expect(sent?.body).toMatchObject({
      name: "Hero",
      goal: "Make a head of product read on.",
      format: { name: "Hero", fields: HERO_FIELDS },
      scorecard_revision_ids: ["card_1"],
      size: "standard",
      starting: { headline: "Analytics for shops", subheadline: "See your numbers." },
      quote_id: "quote_1",
    });
    expect(sessionStorage.getItem(draftKey("proj_1")), "the draft is let go once the work has started").toBeNull();
  });

  it("builds a format from nothing, and has the server key its fields before the founder's version is typed", async () => {
    const keyed = [{ key: "tagline", label: "Tagline", kind: "text", max_length: 40 }];
    const api = routes({ [`POST ${ROOT}/content-formats/check`]: () => json({ fields: keyed }) });
    const { user, address } = await open();
    await user.click(await screen.findByRole("radio", { name: "Something else" }));
    await user.click(next());
    // Next says what it is waiting for: the content's name first, then the first field that cannot be used yet.
    expect(disabled(next()), "a format needs a name and a named field").toBe(true);
    expect(screen.getByText("Still needed: say what this content is called.")).toBeTruthy();
    await fill(user, /^What is this content called/, "Tagline");
    expect(screen.getByText("Still needed: name every field.")).toBeTruthy();
    await fill(user, "What is this field called?", "Tagline");
    expect(screen.queryByText(/^Still needed/)).toBeNull();
    await user.click(screen.getByRole("button", { name: /How long can it be/ }));
    await user.click(screen.getByRole("option", { name: "A length I choose" }));
    await fill(user, "Longest it can be", "40");
    await user.click(next());
    await waitFor(() => expect(address()).toBe(`${WIZARD}/goal`));
    expect(api.sent("POST", `${ROOT}/content-formats/check`)[0]?.body).toMatchObject({
      name: "Tagline",
      fields: [{ key: "", label: "Tagline", kind: "text", max_length: 40 }],
    });
    // A format the founder named names the improvement too, as a ready-made one does.
    expect(screen.getByRole<HTMLInputElement>("textbox", { name: /^Name this improvement/ }).value).toBe("Tagline");
    await user.click(screen.getByRole("checkbox", { name: "Score my current version too" }));
    await fill(user, "Tagline", "Numbers, not hunches");
    expect(draft().starting, "typed under the key the server gave the field").toEqual({
      tagline: "Numbers, not hunches",
    });
    // Editing a field afterwards means the fields are checked again before going on.
    await user.click(screen.getByRole("link", { name: "Back" }));
    await user.click(screen.getByRole("button", { name: "Edit Tagline" }));
    await fill(user, "Longest it can be", "5");
    expect(draft().checked).toBeNull();
    expect(draft().rows?.[0]?.key, "the field keeps its key, so what was typed for it stays").toBe("tagline");
  });

  it("says why the fields were refused and stays on the step", async () => {
    routes({
      [`POST ${ROOT}/content-formats/check`]: () => failure(422, "Tagline: a choice needs at least two choices"),
    });
    const { user, address } = await open();
    await user.click(await screen.findByRole("radio", { name: "Something else" }));
    await user.click(next());
    await fill(user, /^What is this content called/, "Tagline");
    await fill(user, "What is this field called?", "Tagline");
    await user.click(next());
    expect((await screen.findByRole("alert")).textContent).toBe("Tagline: a choice needs at least two choices");
    expect(address()).toBe(`${WIZARD}/fields`);
  });

  it("cannot be opened at a later step until the earlier ones are answered, and keeps its draft over a reload", async () => {
    routes();
    const first = await open(`${WIZARD}/scorecards`);
    expect(first.address()).toBe(`${WIZARD}/format`);
    await first.user.click(await screen.findByRole("radio", { name: "Plain text" }));
    first.unmount();
    const again = await open(`${WIZARD}/scorecards`);
    // The format was chosen before the reload, and its name names the improvement, so every step is open.
    expect(again.address()).toBe(`${WIZARD}/scorecards`);
    expect(await screen.findByRole("heading", { name: "Plain text: what will be written" })).toBeTruthy();
  });

  it("keeps different drafts when switching projects without leaving the wizard route", async () => {
    const saved = {
      mode: "ai",
      source: "template:hero",
      rows: toEditable(HERO_FIELDS),
      checked: HERO_FIELDS,
      format_name: "Hero",
    };
    sessionStorage.setItem(draftKey("proj_1"), JSON.stringify({ ...saved, name: "First project" }));
    sessionStorage.setItem(draftKey("proj_2"), JSON.stringify({ ...saved, name: "Second project" }));
    const { user } = renderWithProviders(
      <>
        <ImprovementWizard />
        <Link to="/p/proj_2/improve/new/goal">Other project&apos;s draft</Link>
      </>,
      { path: `${WIZARD}/goal`, route: "/p/:project/improve/new/:step?" },
    );
    const name = () => screen.getByRole<HTMLInputElement>("textbox", { name: "Name this improvement" }).value;
    expect(name()).toBe("First project");
    await user.click(screen.getByRole("link", { name: "Other project's draft" }));
    expect(name()).toBe("Second project");
    expect(sessionStorage.getItem(draftKey("proj_1"))).toContain("First project");
    expect(sessionStorage.getItem(draftKey("proj_2"))).toContain("Second project");
  });

  it("says how many more scores are needed instead of offering to start", async () => {
    routes({
      [`POST ${ROOT}/improvements/ai/quote`]: () => json(quote({ maximum_credits: "18", shortfall_credits: "10" })),
    });
    const { user } = await open();
    await user.click(await screen.findByRole("radio", { name: "Hero" }));
    await user.click(next());
    await user.click(next());
    await user.click(next());
    await user.click(await screen.findByRole("checkbox", { name: "First impression" }));
    await user.click(screen.getByRole("radio", { name: /^Quick/ }));
    await user.click(screen.getByRole("button", { name: "See the price" }));
    expect(await screen.findByText("10 more credits needed.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "View workspace balance" }).getAttribute("href")).toBe(
      "/w/workspace_1/billing",
    );
    expect(screen.queryByRole("button", { name: /^Start/ })).toBeNull();
  });

  it("reports a refused start and asks for the price again", async () => {
    routes({
      [`POST ${ROOT}/improvements/ai/quote`]: () => json(quote()),
      [`POST ${ROOT}/improvements/ai`]: () => failure(409, "An improvement is already under way for this project."),
    });
    const { user, address } = await open();
    await user.click(await screen.findByRole("radio", { name: "Hero" }));
    await user.click(next());
    await user.click(next());
    await user.click(next());
    await user.click(await screen.findByRole("checkbox", { name: "First impression" }));
    await user.click(screen.getByRole("button", { name: "See the price" }));
    await user.click(await screen.findByRole("button", { name: "Start · up to 18 credits" }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "An improvement is already under way for this project.",
    );
    expect(screen.getByRole("button", { name: "See the price" })).toBeTruthy();
    expect(address()).toBe(`${WIZARD}/scorecards`);
    expect(sessionStorage.getItem(draftKey("proj_1")), "the draft is kept for another try").not.toBeNull();
  });

  it("sends a founder with no scorecard to make one, keeping the draft", async () => {
    routes({ [`GET ${ROOT}/scorecards`]: () => json([]) });
    const { user } = await open();
    await user.click(await screen.findByRole("radio", { name: "Hero" }));
    await user.click(next());
    await user.click(next());
    await user.click(next());
    expect(await screen.findByText("Make a scorecard first")).toBeTruthy();
    expect(screen.getByRole("link", { name: "New scorecard" }).getAttribute("href")).toBe(
      "/p/proj_1/scorecards/new/start",
    );
  });

  it("saves a format to use again, offers it next time, and removes it", async () => {
    let saved: Record<string, unknown>[] = [];
    const api = routes({
      [`GET ${ROOT}/content-formats`]: () => json(saved),
      [`POST ${ROOT}/content-formats`]: ({ body }) => {
        saved = [{ id: "fmt_1", updated_at: "2026-03-07T09:00:00Z", description: "", ...(body as object) }];
        return json(saved[0], 201);
      },
      [`DELETE ${ROOT}/content-formats/fmt_1`]: () => {
        saved = [];
        return new Response(null, { status: 204 });
      },
    });
    const { user } = await open();
    await user.click(await screen.findByRole("radio", { name: "Hero" }));
    await user.click(next());
    await fill(user, /^What is this content called/, " for the pricing page");
    await user.click(screen.getByRole("button", { name: "Save this format to use again" }));
    expect(await screen.findByText("Saved. It will be offered under What next time.")).toBeTruthy();
    expect(api.sent("POST", `${ROOT}/content-formats`)[0]?.body).toMatchObject({ name: "Hero for the pricing page" });
    await user.click(screen.getByRole("link", { name: "Back" }));
    await user.click(await screen.findByRole("radio", { name: "Hero for the pricing page" }));
    expect(screen.getByText("Saved by your team · 2 fields")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Remove Hero for the pricing page from saved formats" }));
    await waitFor(() => expect(screen.queryByRole("radio", { name: "Hero for the pricing page" })).toBeNull());
    expect(disabled(next()), "nothing is chosen once the chosen format is removed").toBe(true);
  });
});
