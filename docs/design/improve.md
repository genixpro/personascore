# Improve

A founder improves a page or a piece of content and wants to know whether the change helped. Improve holds that
work as **improvements**. Every improvement has a name, an optional goal, the scorecards that judge it, a starting
version, later **versions**, and, when the team is ready, a **decision** naming the version they chose.

There are two kinds, told apart by one question: who makes the new versions?

| Kind | Mode | Who makes versions | Where versions come from |
| --- | --- | --- | --- |
| **You revise** | `human` | The team changes the page or document and scores it again. | Later scores of the same page with the same scorecard and grading settings. |
| **AI writes** | `ai` | Persona Score writes versions to a content format, judges them and improves on the best, over rounds. | Versions written and judged by the improvement's own job. |

Both kinds answer the same question in the same words: is a version **better** than the starting version beyond the
judges' noise, **within noise**, or **not better**?

Until 2026-12-10 the two kinds were separate things called a *loop* (one revision, then a decision) and an
*optimization* (with *candidates*). Founders could not tell them apart from their names (user decision,
2026-12-10: "the relevant difference is whether it's a human-driven kind of improvement process … or an automated
recursive self improving loop"). Those words are retired everywhere: in the screens, the API, the agent tools, the
CLI, the stored records and the code.

## Vocabulary

| Word | Means | Replaces |
| --- | --- | --- |
| Improvement | One piece of work to make something better, of either kind. | Loop, optimization |
| You revise / AI writes | The two kinds (`mode`: `human`, `ai`). | Loops tab, Optimize content tab |
| Starting version | What the improvement is measured against: the first score (You revise), or the founder's own text (AI writes, optional). | Baseline, starting candidate |
| Version | Anything later that is judged against the start. | Revision, candidate |
| Round | One pass of writing and judging (AI writes only). | (unchanged) |
| Decision | The version the team chose and why. Recording it completes the improvement. | Outcome |

## Data model

One record, `Improvement`, in the `improvements` collection, with id prefix `imp`. It holds what both kinds share:
`mode`, `name`, `goal`, the pinned scorecards, `starting_version_id`, `best_version_id`, `best_score`, `decision` and who
created it. An AI improvement also holds `ai`: its content format, size, rounds, model, progress and job.

- **You revise.** `starting_version_id` is a completed score run with one scorecard. Its versions are the later completed
  scores of the same scoring input with the same scorecard revision and Judge. They are found, not copied,
  so a score taken from the improvement or from Scoring both count. A You revise improvement has no job.
- **AI writes.** Versions are `Version` records in `improvement_versions`, id prefix `ver`. `starting_version_id` is the
  founder's own version, when given.
- **Decision.** `{version_id, note}`. Either kind can record one, once. A second teammate's decision is refused.


## Where it lives

Improve is one screen and one collection, as Personas is (user decision, 2026-12-10).

- `/p/:project/improve`: every improvement of either kind, newest first. The collection leads with an add tile,
  "Start an improvement". Each item shows its name, its kind ("You revise" or "AI writes"), its starting and best
  score, and where it stands in words: "Score your next version", "Round 2 of 3", "Ready to decide", "Decided".
  In progress and Decided are separate groups.
- `/p/:project/improve/new/:step`: the wizard. Its first step asks **Who will make the new versions?** with two
  cards:
  - **You revise.** "Change the page yourself, score each version, and see whether it beat the start." Then
    *Goal* (name and goal) and *Starting version* (a completed score of this project, or a link to score one).
  - **AI writes.** "Describe the content and Persona Score writes, judges and improves versions for you." Then
    *What*, *Fields*, *Goal* and *Scorecards*, as described below.
- `/p/:project/improve/:improvement`: one improvement. Both kinds show the versions best first against the start,
  each marked better, within noise or not better, and end with the decision form. You revise adds "Score a new
  version", and the side-by-side review of the chosen version against the start. AI writes adds its progress while
  the job runs, and each version's content and what the judges said.

The old addresses (`/improve/optimize…`, `/improve?loop=`) redirect to these.

## Agents and the CLI

Agent tools: `list_improvements`, `get_improvement`, `start_improvement` (You revise), `quote_ai_improvement`,
`start_ai_improvement` and `decide_improvement`. CLI: `pscore improve list|show|start|write|decide`, where
`start` is You revise from a starting score and `write` runs AI writes in the foreground.

## Acceptance checks

- The Improve screen lists improvements of both kinds in one collection, each labelled You revise or AI writes,
  and nowhere says loop, optimization, candidate, baseline or revision.
- Start an improvement opens the wizard on "Who will make the new versions?"; the step strip shows only the chosen
  kind's steps.
- A You revise improvement is started from a name and a completed score, and every later comparable score appears
  as a version, not only the first.
- An AI writes improvement is started from the existing What, Fields, Goal and Scorecards steps and shows its
  rounds, versions and result.
- Either kind records one decision naming a version; a second decision is refused.
- The screens are checked in light and dark themes at 390 and 1440 pixels.

## AI writes: the Fields step

**Who it is for.** A founder or marketer who has never built a form, does not know what a character limit is,
and would not call a headline a "field" unprompted. They arrive from step 1 with either a ready-made format
(a hero, an ad, pricing plans) or a blank one.

**Their task.** Confirm that the fields match their content, change the ones that do not, and go on. With a blank
format, describe the content one field at a time.

**Success.** A founder with a ready-made format reads the step on one screen and presses Next without opening
anything. A founder building their own is asked one plain question at a time and always knows what is still missing.

### Behavior

1. **The list is the summary.** Each field is one row: its name and a sentence of what it is held to ("Up to 60
   characters.", "From 2 to 4 of these."). A group's own fields are rows set in under it. Nothing else is shown
   until the founder asks for it. There is no separate preview: the list is what each version will have.
2. **One field is edited at a time.** Edit opens that row's questions under it and closes any other. Done closes
   it. A blank format opens with its one field ready to fill in. Add a field adds a row and opens it.
3. **The questions are asked in a fixed order, in fixed words.** What is this field called? What goes in it?
   Then that kind's own questions, then how many there are, then anything the AI should know. Visible labels never
   splice the field's name in; the row's buttons carry the name for screen readers ("Edit Headline").
4. **The kind is chosen from cards with examples**, not a dropdown: Text, Number, One of a list, Yes or no,
   Group of fields. A group is not offered inside a group.
5. **Length is chosen in words.** "A few words", "A line", "A sentence or two", "A paragraph", "Any length", or
   "A length I choose", which shows the box for a number of characters and says about how many words that is.
   A ready-made format's own limit (an ad platform's 90 characters) shows as a length I choose.
6. **How many is asked of every field**, in view: "Just one" or "More than one", then the fewest and the most.
   It is the setting that defines a list of features or a set of pricing plans, so it is not under More options.
7. **More options holds only what is rare**: a shortest length, that the text must be a web or email address, and
   that it may run over several lines. It opens by itself when one of them is set, so a setting in force is never
   hidden.
8. **Moving and removing are in a menu on the row.** Remove asks first when the field has a name, since it also
   discards the field's settings and, for a group, its fields. The last field cannot be removed.
9. **What is missing is said where it is missing.** A row that cannot be used yet says why under its name, and
   the step says the first thing still needed beside Next, including a missing name for the content.

### What we borrowed

Form and survey builders made for non-technical people: the name comes first and the kind second; a new field is
short text, the commonest kind; choices are typed one to a line; "more than one" is a switch on any field, not a
kind of its own; and the collapsed list doubles as the preview. Nothing on the step says schema, string or array.

### Acceptance checks

- A ready-made format shows every field as a row with its limits in words and no input for any field's settings.
- A blank format opens its first field for editing; naming it and pressing Next is enough to go on.
- Opening one field closes the other; Done returns to the list.
- Choosing a length in words sets the limit each version is checked against; a limit outside the list shows as a
  length the founder chose, with its number.
- "More than one" is reachable without opening More options, for a field and for a group.
- A group's fields can be added, edited, moved and removed, and a group is not offered inside a group.
- Removing a named field asks first; the last field cannot be removed.
- A row with a problem says so under its name, and the step says what is still needed beside Next.
- No visible label contains a field's name spliced into a sentence, and no developer's word appears.
- The step is checked in light and dark themes at 390 and 1440 pixels.
