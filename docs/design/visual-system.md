# Interface conventions

Build controls and layout from the shared UI kit. Maintain semantic color, type and spacing values in the token source. Regenerate CSS and TypeScript using `./pscore ui tokens`. Check contrast, keyboard operation, visible focus, and layout at 390 and 1440 pixels in both themes.

## Measures: score and confidence

Two things are measured on every screen that shows a result: how good the content is for a persona (the score) and
how far that score can be trusted (confidence). Each has one glyph scale, so a founder who has learned the symbol
on one screen reads it on every other without a legend. Both are in `general/frontend/ui/display/Measures.tsx`
and shown in full in the gallery.

**Score is a dial.** It is the logo's dial reduced to a glyph: a gauge open at the bottom, whose arc fills and whose
needle swings clockwise as the score rises. It has thirteen levels. Three cover everything under 50 (0–19, 20–34,
35–49), where a few points either way change nothing a founder would do. From 50 there is a level every five
points, up to 95–100, where the arc is complete. The needle points straight up in the high 60s, left at 35–49 and
right at 85–89, so the middle of the dial is the middle of the scores people actually get. The level follows the
score as printed (a whole number), so the glyph and its figure never disagree.

**Confidence is a diamond that takes shape.** Dotted lines mean provisional and solid ones mean settled wherever
people draw, so the diamond is dotted at very low confidence, four broken strokes at low, a closed outline at
moderate, an outline with a solid core at high and solid at very high. The picture says how firm the figure is
without saying how that was worked out, so it stays right if confidence later comes from something other than the
spread of the gradings. The kit draws the five levels; the module that owns the figure decides the level.

**Rules for both:**

- The two never share a silhouette (round and open, square on its point), so neither is mistaken for the other.
- Shape carries the level, never colour. A glyph takes the ink of the text, sheet or chip it sits in, which keeps
  red and amber for severity and works unchanged in both themes.
- One picture per level, drawn by one function on the 16px grid, at four sizes only: `sm` (16px) in a table row,
  `md` (24px) on a line of text, `lg` (32px) in a card, `xl` (48px) as a headline. No screen draws its own.
- A glyph is a picture of a figure or a word, never the only way to read it. Screens use the marks: `ScoreMark`
  (dial, then the whole-number figure; read out as "Score 72") and `ConfidenceMark` (diamond, then its word; read
  out as "High confidence"). A mark drawn as the glyph alone keeps its spoken text.
- `framed` draws a mark as a chip, for where it stands alone (a card's corner, a list row). In a sentence or a
  table cell it is unframed. A score can carry its confidence in the same mark (`ScoreMark confidence`).

A founder comparing outcomes sees the same dial, rounded number and agreement diamond for a scored capture
in the library, scorecard header, persona's linked cards, history, run sheet and improvement review. The library
names the content and earlier revision beside the latest score. In comparisons each diamond belongs to one result.
The ruler, range, passing mark and signed change retain their own meanings. Candidate lists and optimization
results use the same dial, with agreement across complete checks of that candidate.

Agreement measures repeatability within one evaluation. Compute the sample standard deviation in score points
from successful weighted totals, or from the repeated scores of that exact criterion. The [observed grading spreads](grading-agreement.md) set inclusive upper
limits of 0.5, 1.5, 3 and 4.5 points for very high, high, moderate and low agreement. Larger spreads are very low.
On scoring screens, only the diamond represents agreement visually. Its spoken label identifies the level. A single grading has no agreement diamond. Historical evaluations retain their totals; older criteria can show their original ranges.

For a researcher reviewing persona findings, the diamond and a short reason describe the model's assessment of
the evidence for that particular claim, role summary or modeled estimate. Source backing, publication intervals
and citations remain visible. Shared previews use the same assessment. Unassessed research has no diamond.

Acceptance criteria include consistent agreement across summary and detail, a visible zero score, no agreement
from a single grading, preserved citations after assessment parsing, and distinct before/after readings on paper.

## Loading and refresh

Keep the shell and page heading usable during reads. Give the waiting region an accessible status. Show a retry for failed initial reads. Preserve a resolved view during a background refresh while clearly reporting a refresh failure. Keep submitted drafts recoverable and prevent duplicate submissions.

### Starting while the backend is asleep

A founder opening the hosted app after a quiet spell needs to know it is coming, because the backend scales to zero and can take a minute to answer. The page itself comes from a static host. Every address opens on the same start-up page, before the shell.

- An ordinary start shows only the short starting state. After 1.5 seconds the page says Persona Score is waking up, why, and that it will open by itself.
- Gateway timeouts and unavailable answers are part of waking. The page keeps asking for three minutes, then reports that the app could not start and offers a retry. Other failures are reported straight away.
- A signed-out visitor can sign in during a long wait, using the public Firebase settings published in the page. The app opens only after the server's own settings arrive, because only the server can see a delegated agent session.
- The remembered theme applies during the wait. Development and self-hosted installations publish no settings and follow the same states.

## Acceptance checks

Exercise an initial read, empty result, failure and retry, and data refresh. Use fixture data for UI tests and the browser gate. Verify the accessible name and state of every control and respect reduced-motion preferences.

On phones, the shell keeps each newly focused control in the main content below the sticky menu bar, so people can see where they are when tabbing in either direction. Check this on Billing by scrolling past a credit pack and using Shift+Tab to return to its Buy pack button.

When people follow a link to another screen, focus moves to the main content on desktop and after the phone menu closes. A screen that sets its own focus keeps it. Filter, tab and anchor changes within a screen keep their own focus behavior.

On API keys, move focus to the Save your new key heading when a workspace owner creates or replaces a key. The heading announces the result, and the next Tab reaches the one-time key field, followed by Copy key. The instructions below the heading explain when to save it.

In the development UI kit gallery, the component index sits above the previews on narrow screens. Phone examples use 375 pixels when space permits. Dialogs and their nested controls use the theme of the example that opened them and still overlay the window.

## Building a screen

The workspace screens (Billing, API keys, Team, Agent connections) were found flat on 2026-12-09, after the rest of
the app had moved onto this system. They used the kit's controls but not its surfaces: fields, text and buttons
sat straight on the page, forms stretched across the window, and each list of keys or members was improvised from
`Stack` and `Text`. Nothing in lint could see it, because the fault was what the screens left out. This guide is
how a new screen avoids that. Use the [screen audit](#check-a-screen) to check it.

**Start from the founder's task.** Name the one thing the screen is for. That is its primary action, in the
header or at the foot of its form. Then assemble the screen from the frame above, in order:

1. A back link, when the screen is reached from a list (`<Link>` directly on the `Page`, above the header).
2. `ScreenHeader`: the title, one line of explanation in words a founder uses (not an id), and the page actions.
3. `SectionTabs`, when the screen has sections.
4. `Filters`, when the screen filters what follows.
5. Sections: a `Section` heading on the page, and under it the kit part for what the section shows.

**Choose the kit part by what the section shows:**

| The section shows | Use | Not |
| --- | --- | --- |
| A form that is the section's purpose | `FormCard`: fields at the form measure, actions in its footer | Fields in a `Stack` on the page; a full-width submit button |
| A form too long for one card | One `Panel` per group, then `FormActions` under the last | Buttons in a loose `Inline` |
| Things the founder manages and acts on (keys, members, invitations, connections) | `ItemList` of `Item`s: an `Avatar` for a person, title, `StatusMark`, a line of details, the row's actions | A `Panel` per item holding lines of `Text` |
| Records to compare across columns | `Table` on a flush card (`Section card="flush"` or `Panel padding="none"`) | A table on the page with no frame |
| Choosing from more things than fit on a screen (a committee's members, a scorecard's source) | `Finder`: the chosen at the top, a search, the screen's filters, matches a page at a time | A `ChoiceList` or `Select` of every one |
| Things to open (personas, scorecards) | A `Grid` of `Panel lift` cards or tile links | Rows of links |
| The way to add to a collection that is shown as a grid or a list | `AddTile`, first in the grid, the rows, the `ItemList` or the stack of cards, opening a wizard (`href`) or a dialog (`onPress`); the `Empty` state's action when there is nothing listed | A "New …" button in the header |
| A short form opened from a row or a button (inviting a teammate, renaming) | `FormDialog`: a field or two, Cancel, then the action | A form that is always open above the list it adds to |
| The one figure the screen is about | `Stat`, as the view's one `featured` surface | A heading with a number in it |
| A score, or how far to trust one | `ScoreMark`, `ConfidenceMark` (see [Measures](#measures-score-and-confidence)) | A bare number, a coloured dot, a one-off meter |
| A grading model, how hard it thinks, or how many scores it gives | `ModelFace`, `EffortMeter`, `ScoreBlocks` | A model identifier on its own, a logo without its name, a face on anything that is not a model |
| A small whole number people nudge up and down | `Stepper` | A `Select` of twenty numbers |
| Labels and their values | `Facts` in a card | "Label: value" sentences |
| Anything else: explanation, a code to copy, a few actions | `Section card` | `Text` and buttons on the page |
| Nothing yet | `Empty`, saying what will appear here and how | A bare "No keys issued yet." |

**And for what goes in them:**

- **Statuses** are a `StatusMark` (Active, Revoked, Owner), never words run into the details.
- **Row actions** are small buttons, at most two (secondary first, then quiet); more go in a `Menu`, the `RowMenu` given to an `Item`'s `menu`, which stays at the row's end on a phone.
- **Irreversible actions** (revoke, remove, delete) open a `ConfirmDialog` whose confirm button names the action.
  They never fire on one click or confirm inline.
- **Links carry no underline at rest** (decided 2026-12-10: fewer words, more pictures). A link is marked by what
  it is instead: the name of a row or a card, or words with a glyph (`Link icon` before the words for what it does:
  `back`, `plus`; `Link iconEnd` after them for where it goes: `forward` to another screen, `external` out of the
  app). The coral underline comes under the pointer and on keyboard focus. A link-styled button
  (`Button variant="link"`) and an inline `Disclosure look="link"` follow the same rule, so each has a glyph.
- **A familiar action is a glyph alone**: `IconButton` or `IconLink` for remove (bin), take off a list (cross),
  edit (pencil), row details (chevron), close, back, share and the phone menu. Its `label` names the thing it acts
  on ("Remove Dana", "Edit job title"); that label is the accessible name and the tooltip, so nothing is lost by
  not drawing the word. Keep the word on an action with no settled picture (Approve, Resend, Revoke) and on Cancel
  and the confirm of a form or dialog. `framed` puts it among framed buttons (a header, a wizard's Back).
- **Names, not ids.** Show a project's or person's name. An id belongs on a faint second line, if anywhere.
- **Dates** come from `formatDate` or `formatDateTime`, never `toLocaleString`.
- **One featured surface and one primary action** per view, as above.

**What may sit on the page without a card:** the header, a back link, section headings with their notes and
actions, section tabs and step strips, `Filters`, `FormActions`, a `Toolbar`, the loading, empty and error
states, and status or alert messages. Everything else is in a card, a sheet, a table or a dialog.

**When the kit has no part for it,** add one to the kit rather than composing it in the screen. That means a
component in `general/frontend/ui/`, a test beside it, gallery examples in both themes, and a row in the
tables above. FormCard, ItemList, Stat, Filters and FormActions were added this way on 2026-12-09. A screen built
from a one-off composition is the next screen to drift.

### Check a screen

Before pushing, run `./pscore ui audit` and `./pscore check --snapshots`. Look at each screen it reports as
changed since the last version (before, after and diff images in `.local/ui-diffs/`) in both themes and at phone
width, and give the screen's fixtures in `browser_driver.py` at least one populated row,
so the audit sees the rows and not only the empty state.


Use the shared screen header with breadcrumb navigation. Include loading, error and action states in the screenshot fixtures. The snapshot gate compares each screen and its control positions with the last version.

## Score results

A score result (a scoring run, an improvement's version review) is a `Sheet` from the paper kit. It was first drawn as a
printed form marked by hand: a serif face, red-pen notes, a tilted grade circle and a double frame. On screen that
was a second visual language covering most of the page, so the screen now draws the sheet from the system's own
parts (decided 2026-12-10) and keeps the form look for paper, where it belongs.

- **The sheet is a card**: white, the card's edge, radius and shadow. No inner frame, and hairlines between its
  rows. The ink frame is kept for the headline score alone (`SheetBox`), the result's one featured figure.
- **One face and one size for words**: DM Sans at the body size. Labels ("Evidence", "To improve") are the small
  semibold label in sentence case; capitals stay with severity badges.
- **No red words.** What to improve is in ink, marked by the improve glyph. Red stays with severity: the stamp of
  a result below the blocking line.
- **Marks are flat**: a grade is a small ruled chip and a stamp a small tag, neither tilted. The ruler keeps its
  gold range band, drawn on the system's hairline and ink.
- **Nothing the header already says.** The screen's header names the page, the viewport and the time; the sheet is
  headed by the scorecard's name (or "Panel results") and its score. The particulars a printed form needs (address,
  viewport, date, who scored it) are on the sheet for print only (`print-only`).
- **A single scorecard is not a disclosure**: its criteria are listed under the header, which links the revision
  used. A panel run lists its scorecards as rows that open.
- **The capture sits beside the result** as a rail at the end of the row (`Columns layout="rail"`): a preview of the
  captured page, its facts, and the button that opens it, next to the findings that cite its pages. Its heading is
  inside its card, as the sheet's is, so the two cards start on one line. Below 860px of page area it follows the
  result, so the result is still read and reached first. The run's estimated cost is the faint last line of that
  card.
- **Printed**, the sheet is the page alone and takes the form look back: the serif for its title and notes, the pen
  for what to improve and for the circled grade.

