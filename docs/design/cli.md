# Local Persona Score CLI

A developer can grade a build from the terminal, generate and research personas from a product brief,
or save that work in a folder and return to it later. A one-off command can run in an existing
repository and emit JSON to another tool. The existing `pscore dev` entry point starts the web app.

| Acceptance check | Pass condition |
| --- | --- |
| Local scoring | Grade a public URL, PDF, or static HTML page using the same criterion validation and repeat aggregation as a web score. |
| Portable inputs | Read JSON and YAML definitions from arbitrary paths and write one structured result to stdout or to an explicit path. |
| Persistent memory | Initialize an explicit folder, create a project, save personas and cards, and retrieve a run and its evidence in a later invocation. |
| Foreground work | Show progress on stderr and return a failing exit status if every scorecard fails. |
| Provider and evidence boundaries | Use the caller's Vertex credentials, preserve public URL restrictions, and render static HTML with bundled assets only. |

## Running the CLI

Use the checkout's `pscore` executable. It resolves dependencies from the checkout and reads paths
relative to the calling directory. Model-backed commands use Vertex application default credentials
and the checkout's model settings. When grading, the PDF and rubric are sent to Vertex. When
generating or researching personas, the relevant brief and persona description are sent to Vertex.

```sh
./pscore scorecard template --out card.yaml
./pscore score run --pdf capture.pdf --scorecard card.yaml --output json
./pscore score run --html dist/index.html --scorecard card.yaml --out report.json
./pscore persona suggest --brief brief.yaml --output json
./pscore persona research --brief brief.yaml --persona buyer.yaml --out research.yaml
```

A brief is an object with `brief` and optional `url`, `category`, and `alternatives` fields.
A persona file has `name` and optional `segment`, `description`, `buying_role`, and `weight`.
`persona suggest` returns an array of definitions that can be selected individually as input to
`persona add` or `persona research`. `scorecard template` emits a valid editable definition.
`score run` accepts up to 20 cards and PDFs of up to 12 pages and 20 MiB. For URL and HTML capture,
install Chromium with `./pscore install`. The HTML preview uses files in the entry file's directory,
including nested stylesheet, image and font assets. Build interactive pages to static HTML before
using that preview.

```sh
./pscore workspace init ./study
./pscore project create "Pricing page" --workspace ./study --brief brief.yaml --output json
./pscore persona add buyer.yaml --workspace ./study --project PROJECT_ID
./pscore scorecard add card.yaml --workspace ./study --project PROJECT_ID
./pscore score run --pdf capture.pdf --card CARD_ID --workspace ./study --project PROJECT_ID --output json
./pscore score show RUN_ID --workspace ./study --project PROJECT_ID
```

Workspaces keep versioned JSON records, evidence PDFs, and provider call metadata under
`.personascore/`. The folder can live anywhere. Its owner decides what to include in version control.
The terminal uses a foreground invocation and files, and the web app uses MongoDB and its job lifecycle.

## Authoring and improvement

Use `project analyze URL` to generate a portable brief and `project set-brief FILE` to accept it in a
workspace. `project list` discovers saved projects. `persona list`, `persona show`, and `persona research-show` retrieve saved records.
`committee add FILE` accepts a name and a `members` array of objects with a project persona ID
(`persona_id`) and a `weight`. Use `committee edit ID FILE` to apply a partial update.

Use `scorecard draft NAME DESCRIPTION --brief FILE` for a one-off proposal. In a workspace, select
the project and optionally pass `--committee ID` to author from its personas and grounded research.
Save the proposal explicitly with `scorecard add`. Use `scorecard list`, `show`, `revise`, and
`archive` to work with the immutable revisions.

```sh
./pscore content-format template hero --out format.yaml
./pscore optimize run "Homepage hero" --brief brief.yaml --format format.yaml \
  --scorecard card.yaml --size quick --out optimization.json
```

Use `content-format save` to keep a reusable format in a workspace, then pass its ID with
`optimize run --format-id`. `optimize show` retrieves the completed result. `improve start GOAL
BASELINE_ID` and `improve finish LOOP_ID REVISION_ID DECISION` record decisions with two comparable
runs. Use the same `score run --subject LABEL` for differently named files that show revisions of
the same page.

## Engineering follow-through

The terminal and web surfaces share the model processing for product reads, persona generation and
research, rubric calibration, grading, and optimization. The repository layer shares scoped document,
scorecard revision, and optimization state contracts. Continue moving legacy hosted access methods
behind typed repository contracts as the web services are migrated.

## Concurrent development

Developers running agents in several worktrees share the machine’s CPU and memory.
In the terminal, `./pscore test` (including edit and commit profiles) and the backend
coverage stage of `./pscore check` use at most four pytest workers per invocation.
On smaller machines pytest can choose fewer. Set `PYTEST_XDIST_AUTO_NUM_WORKERS=2`
to reduce the count further for a busy machine.
