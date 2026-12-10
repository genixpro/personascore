# Project overview

Where a project opens (`/p/:project`). It answers three questions in order: where does the project stand, what
needs me, and what do I do next. It replaced a page that showed the product's brief, the panel as chips and a
three-step checklist that stayed on screen after every step was done (redesigned 2026-12-10; the user chose the
combined direction from five explored: "I accept your recommendations. Let's just move to building the full
version.").

## Who it is for

**The persona.** A founder or marketer, often working alone, who comes back to the project now and then: usually
after changing a page, to score it again and see what moved.

**Their task.** Pick the work back up without remembering where it was left: see the one thing that needs them,
do it, and check the latest scores on the way.

**Success.** A returning founder reaches the right screen in one click from the overview. A new founder always
knows the next step towards a first score and is never shown a finished checklist.

## Behavior

1. **The header names the project.** Under the name is the product's website, as a link that opens in a new tab
   when it is a web address and as plain text otherwise. The product description is reference, not something to act
   on, so it sits in full in a Product section at the foot of the page. The section omits a missing website or description:
   nothing in the app edits them yet, so a "Not set" would lead nowhere.
2. **A project with no score shows the path to one.** Four steps, each done by what the project holds, never by
   hand: add a persona, research one, build a scorecard, score a page. One step is next. It is the page's one
   featured surface and carries its one primary action. A project that already has a scorecard is asked to score
   a page, whatever the earlier steps say, since a scorecard needs no persona. While that first score is being
   worked out, the action is to watch it. Under the path an empty state says what will appear after the first
   score. On a phone the steps stack, so the ones that are not next keep only their name and status and the next
   one stays on the first screen.
3. **The path retires at the first score.** Once any run has finished with a score, the path is gone for good and
   the page shows the two parts below.
4. **Next up is one thing.** The page's featured card holds the single most useful action and its one primary
   button. The next three follow as a short list under "After that"; anything further is left to its own screen.
   The order is fixed, most pressing first:
   1. a run or an AI writes improvement that is working now;
   2. an open You revise improvement whose page has been scored again since its starting version: keep the changes?
   3. an open You revise improvement still waiting for that new version;
   4. the lowest latest score below 90 that no open improvement already starts from;
   5. a page whose latest run failed;
   6. a persona that has not been researched;
   7. a researched persona with no scorecard.

   With none of these, the card says the project is up to date and offers to score a page.
5. **An improvement's decision shows its two scores.** The starting version and the new version sit side by side with their ranges
   and dates, on one ruler, with the change and whether it is beyond noise, in the words the revision review uses.
6. **Latest results has three lenses on the same scores.** Scores (one tile per scorecard), Personas (one per
   persona) and Pages (one per page or document). The switch sits on the section's heading, beside what it
   changes, and the browser remembers the choice as it does for the Grid and List switch. Scores is the
   default.
   - **Scores.** Each active scorecard with its latest score and range, the change from the previous run
     of the same card on the same page, and both on a ruler. A card never scored says so and offers to score a
     page.
   - **Personas.** Each persona with the scorecards that use them as their authoring source and their latest scores. Under the lowest is that
     evaluation's weakest criterion and what to improve, quoted from the scorecard as a margin note. The portrait is
     the small profile portrait: it identifies the persona and does not lead the tile. A persona with nothing to
     show says what is missing and links to it: research, a scorecard, or a first score.
   - **Pages.** Each page or document the panel has graded, with its cover when the run has one, when it was last
     scored, each scorecard’s score and change on that page, and the way to score it again. A failed or running latest
     run is marked.
7. **A score is never a bare number.** It is the shared score mark (the dial, the figure and the agreement
   diamond when the run has one, as in docs/design/visual-system.md) with its range. A change shows its sign and whether it
   is beyond noise, in words, never by color alone.
8. **Lists that fail to load are said once.** The project itself failing to open shows the error and nothing else.
   The personas, scorecards or runs failing shows one error with a retry in place of the results. Improvements
   failing to load only removes their entries from Next up; Improve reports the failure.

## Placement

The overview summarizes every project module, so it sits above them: the `insights` module
(`personascore/insights/frontend`), the layer `pyproject.toml` already places over scorecards and improvements.
It was in the workspace module, which may not import the modules it now draws scores, covers, avatars and
addresses from. The address and the screen id (`project-overview`) are unchanged, and the sidebar still opens it
as Overview.

## What we borrowed

- A dashboard is for monitoring at a glance: an overview, then what needs attention, then the way to act
  (Stephen Few, "Why Most Dashboards Fail").
- One primary action, with the rest disclosed after it (NN/g on progressive disclosure; Hick's law).
- A setup checklist of five steps or fewer that completes itself and gives way to status and actionable items
  (Shopify's app onboarding and home page guidance).
- Completed steps stay quiet so the open one draws the eye (GOV.UK, "Complete multiple tasks").
- An empty region says what will appear and offers one way forward (NN/g and Carbon on empty states).
- A score comes with its comparison and range, on a bar, never a gauge (Few; NN/g on preattentive attributes;
  Tufte on sparklines).
- Recent work is offered for recognition, so nothing has to be recalled (NN/g, recognition and recall).
- A face identifies; it should not carry the message. Human-like presentation of AI output can cost trust, so the
  Personas lens leads with the scorecard's finding (NN/g on trust in AI; Yee, Bailenson and Rickertsen 2007).

Not established by anything we found: that an action-led home page outperforms a metric-led one. Leading with
Next up rests on the principles above, and is the first thing to revisit if founders skip past it.

## Acceptance checks

- A project with no finished score shows the four steps with exactly one marked next, and no Next up or Latest
  results. Each step is done by the project's own records.
- A project with a scorecard and no score is asked to score a page.
- A project with a finished score shows no steps.
- Next up shows one primary action; After that shows at most three more, in the fixed order.
- An open You revise improvement with a later score of the same page and card asks for the decision and shows both scores and the
  change in the version review's words; without a later score it asks for a new version.
- The weakest score is not offered when an open improvement already starts from it.
- With nothing pending the page says so and offers to score a page.
- The three lenses show the same latest scores; the chosen lens survives a reload.
- A score never appears without its range; a change never appears without "beyond noise" or "within noise".
- The website is a link only when it is a web address, and opens in a new tab.
- A project that cannot be opened shows why and nothing else; results that cannot be loaded show one error.
- The page follows the project's event stream.
- Checked in light and dark themes at 390 and 1440 pixels.
