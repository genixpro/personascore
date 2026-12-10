# Interface conventions

Build controls and layout from the shared UI kit. Maintain semantic color, type and spacing values in the token source. Regenerate CSS and TypeScript using `./pscore ui tokens`. Check contrast, keyboard operation, visible focus, and layout at 390 and 1440 pixels in both themes.

## Loading and refresh

Keep the shell and page heading usable during reads. Give the waiting region an accessible status. Show a retry for failed initial reads. Preserve a resolved view during a background refresh while clearly reporting a refresh failure. Keep submitted drafts recoverable and prevent duplicate submissions.

## Acceptance checks

Exercise an initial read, empty result, failure and retry, and data refresh. Use fixture data for UI tests and the browser gate. Verify the accessible name and state of every control and respect reduced-motion preferences.

## Building a screen

The workspace screens (Billing, API keys, Team, Agent connections) were found flat on 2026-12-09, after the rest of
the app had moved onto this system. They used the kit's controls but not its surfaces: fields, text and buttons
sat straight on the page, forms stretched across the window, and each list of keys or members was improvised from
`Stack` and `Text`. Nothing in lint could see it, because the fault was what the screens left out. This guide is
how a new screen avoids that, and the [audit](#enforcement) is how it is checked.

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
| Things the founder manages and acts on (keys, members, invitations, connections) | `ItemList` of `Item`s: title, `StatusMark`, a line of details, the row's actions | A `Panel` per item holding lines of `Text` |
| Records to compare across columns | `Table` on a flush card (`Section card="flush"` or `Panel padding="none"`) | A table on the page with no frame |
| Choosing from more things than fit on a screen (a committee's members, a scorecard's source) | `Finder`: the chosen at the top, a search, the screen's filters, matches a page at a time | A `ChoiceList` or `Select` of every one |
| Things to open (personas, scorecards) | A `Grid` of `Panel lift` cards or tile links | Rows of links |
| The way to add to a collection that is shown as a grid or a list | `AddTile`, first in the grid or the rows; the `Empty` state's action when there is nothing listed | A "New …" button in the header |
| The one figure the screen is about | `Stat`, as the view's one `featured` surface | A heading with a number in it |
| Labels and their values | `Facts` in a card | "Label: value" sentences |
| Anything else: explanation, a code to copy, a few actions | `Section card` | `Text` and buttons on the page |
| Nothing yet | `Empty`, saying what will appear here and how | A bare "No keys issued yet." |

**And for what goes in them:**

- **Statuses** are a `StatusMark` (Active, Revoked, Owner), never words run into the details.
- **Row actions** are small buttons, at most two (secondary first, then quiet); more go in a `Menu`.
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

**Before pushing,** run `./pscore ui audit` and `./pscore check --snapshots`. Look at each screen it reports as
changed since the last version (before, after and diff images in `.local/ui-diffs/`) in both themes and at phone
width, and give the screen's fixtures in `browser_driver.py` at least one populated row,
so the audit sees the rows and not only the empty state.


Use the shared screen header with breadcrumb navigation. Include loading, error and action states in the screenshot fixtures. The snapshot gate compares each screen and its control positions with the last version.
