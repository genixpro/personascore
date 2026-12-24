# Persona portraits

Every persona gets an invented first name and a drawn portrait. This page records what a portrait is for, how one
is made, and how we know a change to the recipe made portraits better.

## Who it serves

A founder or marketer scanning a panel of eight personas, or one row of a scoring result, needs to tell at a glance
which persona is which. The job title is the persona's identity, so the picture has two jobs:

1. **Show the job.** A customer support representative wears a headset. A chef holds a pan. An outsider who has
   never met the role should be able to guess it from the picture.
2. **Show a different person each time.** Two personas on one panel never look like the same person in two
   photographs.

A portrait is display only. Research and scores never use it as evidence about the role.

## What went wrong before

Portraits were head-and-shoulders drawings in which props and job cues were forbidden, pose and expression were
fixed, clothing was one colour, and the model was asked to vary people by itself. The result was one pleasant face
in many hair colours: no job, and no individual.

## How a portrait is made

| Step | Who decides | What is decided |
| --- | --- | --- |
| Casting | Code, from the persona's id | Gender, age, complexion, hair, build and face shape. No trait follows from the job. |
| Design | The analysis model | A first name, the cast face as a caricaturist sees it, and three concepts for showing the job: a prop, an outfit and a working pose each. |
| Drawing | The image model | One candidate per concept, drawn at the same time from a prose brief with a fixed frame and style. |
| Choosing | The grader, with two fixed scorecards | The candidate that is kept. |

The code is in [characters.py](../../personascore/personas/backend/characters.py) and
[portraits.py](../../personascore/scorecards/backend/portraits.py).

**Casting is done in code** because a model asked for variety returns its favourite person. The same id always
casts the same person, so a redraw shows the same individual. One thing outranks the casting: a first name the
persona already goes by. When a redraw keeps a name that is clearly a woman's or a man's, the designer reports that
gender and the person is drawn to match.

**The prop is the job's popular cliche**: an object outsiders associate with that job and no other. A tablet,
laptop, phone, notebook or clipboard does not qualify, because every office job has one. The humour is in the job,
never in the person: the person looks healthy, capable and dignified.

**The frame is fixed**: a square, cropped at the waist, body turned three-quarters, the head centred in the top half
at a third of the image height, one solid circle of the persona's colour on cream. The app relies on this frame to
cut the head crop.

**The style is polished, not zany.** An earlier round pushed exaggeration (large heads, gag props) and read as
unprofessional in business software. Face shape and expression carry moderate emphasis; the body keeps believable
adult proportions.

### Choosing with scorecards

Candidates are judged by the same grader that scores pages, reading the picture as a one-page capture. Two fixed
rubrics live in [rubrics.py](../../personascore/scorecards/backend/rubrics.py):

- **Portrait defects** (anatomy, lettering). Image models add a third hand or scribble pretend text on a screen. A
  candidate below 50 on either criterion is rejected and its appeal is not graded. Scorecards have no veto
  criterion, so code applies this line.
- **Persona portrait**, for the survivors: job reads at a glance (30), distinct individual (20), professional
  polish (20), kind and dignified portrayal (10), face readable when small (10), clean on-style drawing (10). The
  card's description names the job the picture should show.

The best passing candidate is kept. If the grader could not read a candidate, it still beats a rejected one. If all
three are rejected, the least defective is kept: a persona with a flawed portrait is more use than one with none.
An installation whose analysis model cannot grade a capture draws one candidate and keeps it.

Each card is graded once by the analysis model. The three candidates are compared with each other, so the choice
does not need a quoted Judge or repeats.

### Two sizes

A waist-up figure is too much for a chip 24 pixels wide. Each character stores the 320-pixel portrait and a
160-pixel head crop cut from the frame above. Cards and the profile header show the portrait. Chips, list rows and
the preview header show the head crop. A portrait drawn before the crop existed has none and is shown at every
size, as before; it already frames only the head.

## Screens

No screen changes its layout. The persona card grid and the profile header show the new portrait where the old one
was. Chips, list rows and previews show the head crop in the same slots. The character job reports three stages:
designing, illustrating, choosing.

## Evidence

Five prompt recipes were compared on the same eight roles, 80 to 104 pictures in all, each graded twice on Gemini
3.8 Flash with the scorecards above (December 23 and 24, 2026).

| Recipe | Mean total | Job | Individual | Polish | Kind | Rejected for defects |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Waist-up with prop, model chooses the person | 64.4 | 63 | 70 | 59 | 62 | 3 of 8 |
| Cast in code, three concepts | 65.0 | | | | | |
| Bold caricature | 60.4 | | | 49 | | |
| Professional, generic props | 66.3 | 59 | | 71 | | |
| **This design** | **67.7** | 64 | 68 | 70 | 71 | 3 of 24 |

Limits of this evidence: the totals span a narrow range (about 51 to 72 across pictures), the mean gap between two
gradings of one picture was 0.75 points, and eight roles is a small sample. The table supports "no worse on the job
and the individual, clearly more polished and kinder, far fewer defects kept". It does not support fine ranking
between the top recipes. The builder chose the first recipe's props and individuality and rejected the bold
caricature as "too zany, not professional enough"; this design combines the two.

Both rubrics passed the scorecard quality check (pass mark 80) three times each with no anchor issues: Persona
portrait 90.6, 90.75, 90.6; Portrait defects 84.3, 89.5, 91.0. The defects card rejected seven of the first 80
pictures. Six were confirmed by eye (extra hands, four arms, a timer reading, drawn letters) and one was not
checked. The three rejections among this design's 24 pictures were not checked by eye.

## Cost

A character is one design request, three image requests and up to six grading requests, in place of one design and
one image. Four characters drawn end to end by this code (Gemini 3.8 Flash and Gemini 3.1 Flash Image, December
24, 2026) cost an estimated $1.16 in all, about $0.29 each, and took about 100 seconds each. The earlier recipe's
cost was not measured. The daily limit `MAX_CHARACTER_RUNS_PER_DAY` counts characters, not candidates.

## Acceptance criteria

Each is a behavior test beside the module it names.

- The same id casts the same person, and forty ids cast both genders and a wide spread of complexions, builds,
  faces and hair ([characters_test.py](../../personascore/personas/backend/characters_test.py)).
- The drawing brief names the job, the cast person, the prop and the fixed frame.
- Three candidates are drawn when there is a judge, one when there is none.
- A candidate with a defect loses to a lower-scoring clean one; an ungraded candidate beats a rejected one.
- A redraw keeps the persona's established first name.
- A kept name that is clearly a woman's or a man's decides the gender drawn.
- A portrait without a head crop serializes exactly as before, so no directory version changes by itself.
- The grader sees the defects card first and is not asked about appeal for a rejected candidate
  ([portraits_test.py](../../personascore/scorecards/backend/portraits_test.py)).
- Both rubrics meet the house rules for a calibrated scale.
- Chips, rows and previews show the head crop; cards and the profile show the portrait.

## Redrawing the shared directory once

Portraits in the shared directory were drawn with the old recipe.
[portrait_backfill.py](../../personascore/scorecards/backend/portrait_backfill.py) redraws them. The steps for an
operator are in [troubleshooting](../operations/troubleshooting.md#redraw-the-shared-directorys-portraits).

What it changes, and what it leaves:

- It replaces the published snapshot's picture and keeps the first name, the evidence and the review state.
- A version hashes its content, so the listing gets a new `snapshot_version`. A scorecard that pinned the earlier
  version shows that source's initials instead of its picture, as it does after any newer approval. A preview open
  in someone's browser reports that the listing changed.
- Personas already copied into a project keep the portrait they were copied with. A persona never redraws a
  portrait it has.
- A snapshot awaiting review is not touched. It gets the new style when its own character is next drawn.
- The three editorial listings seeded from this repository carry portrait files beside
  [editorial.py](../../personascore/personas/backend/editorial.py). The command redraws them in the database like
  any other listing. The files in the repository are the old style and still seed a fresh installation.
