# Content optimization

A founder says what a piece of content is made of and which scorecards judge it. Persona Score writes candidates,
scores them and improves on the best. The wizard is at `/p/:project/improve/optimize/new/:step` and has four steps:
What, Fields, Goal and Scorecards. This document records the Fields step. The other steps and the optimization
loop are not written up here yet.

## The Fields step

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
   until the founder asks for it. There is no separate preview: the list is what each candidate will have.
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
- Choosing a length in words sets the limit the candidate is checked against; a limit outside the list shows as a
  length the founder chose, with its number.
- "More than one" is reachable without opening More options, for a field and for a group.
- A group's fields can be added, edited, moved and removed, and a group is not offered inside a group.
- Removing a named field asks first; the last field cannot be removed.
- A row with a problem says so under its name, and the step says what is still needed beside Next.
- No visible label contains a field's name spliced into a sentence, and no developer's word appears.
- The step is checked in light and dark themes at 390 and 1440 pixels.
