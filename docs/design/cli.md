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

## Install from the website

The homepage self-hosting section offers a Bash command for a developer or operator using macOS or
Linux. The website redirects `/install.sh` to the [installer](../../personascore/general/developer_cli/src/pscore/install.sh)
on this repository's main branch. Maintain the source revision and both SHA-256 pins here. A fresh
install must make `~/.local/bin/pscore --help` usable as an ordinary user. A retry must keep the local
configuration and respect any existing command at that path.

```sh
curl -fsSL https://personascore.app/install.sh | bash
```

Minimal Linux images need Bash, curl, CA certificates, tar, gzip and coreutils. On Debian and Ubuntu
these are available through apt, on Fedora through dnf (curl-minimal also supports HTTPS), and on Arch
through pacman. macOS provides BSD tar and shasum. The installer downloads a private copy of uv if
needed. See [uv platform support](https://docs.astral.sh/uv/reference/platforms/).

The same card offers a prompt for a coding agent. The prompt names the outcome and points the agent to the
[agent setup guide](../operations/agent-setup.md), which the website redirects from `/setup.md`. The guide
connects the person's agents and this CLI to their hosted account, and sets up a local copy of the app only
when they ask. Keep the steps in the guide, so they change with the app while the published prompt stays
the same. The pinned source revision must support every command the guide tells an agent to run.

Local web setup and browser-based scoring have additional dependencies. Playwright lists Debian and
Ubuntu among its supported Linux distributions. On Fedora and Arch, use the project's capture
container when you need a supported browser environment.
See [Playwright system requirements](https://playwright.dev/python/docs/intro#system-requirements)
and the [self-hosting guide](../operations/self-hosting.md).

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
Passing `--workspace` explicitly selects this portable format, including for existing folders.

### Working with the web installation

Omit `--workspace` on persistent commands to read and write the web application's configured data
directly. Set `ENV=local` and `AUTH_DEV_USER` to the same local developer identity used by the web
app. New projects go in that user's personal organization. `project list` includes projects from all
their memberships. A project ID supplied to later commands goes through the web membership check.
The API server can be stopped while the command runs.

```sh
./pscore project create "Pricing page" --output json
./pscore project list --output json
./pscore project set-brief brief.yaml --project PROJECT_ID
./pscore persona add buyer.yaml --project PROJECT_ID
./pscore scorecard add card.yaml --project PROJECT_ID
./pscore score run --pdf capture.pdf --card CARD_ID --project PROJECT_ID --output json
./pscore score show RUN_ID --project PROJECT_ID --evidence-out graded.pdf --output json
```

A command with `--project` and no directory uses the configured filesystem, SQLite, PostgreSQL, or
MongoDB records and the installation's artifact store. Research, grading, and optimization use the
installation's job and credit lifecycle. The CLI waits for the job while the web app can display its
progress. A portable scorecard supplied for persisted grading or optimization is saved as a project
revision so the result can refer to its exact rubric. Repeating the command with identical rubric content in
the same project reuses that revision, including after a credit refusal. An explicit `scorecard add`
creates a new lineage each time. Omitting both `--project` and `--workspace` on
a command with portable file inputs keeps the one-off, foreground behavior.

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
scorecard revision, and optimization state contracts. The installation mode uses the same scoped services as the web application.

## Concurrent development

Developers running agents in several worktrees share the machine’s CPU and memory.
In the terminal, `./pscore test` (including edit and commit profiles) and the backend
coverage stage of `./pscore check` use at most four pytest workers per invocation.
On smaller machines pytest can choose fewer. Set `PYTEST_XDIST_AUTO_NUM_WORKERS=2`
to reduce the count further for a busy machine.

## Scoring a native document

Use `./pscore score run --file proposal.docx --scorecard card.yaml` for a native draft.
Office, OpenDocument, and UTF-8 text inputs use the pinned Gotenberg LibreOffice image through Docker.
Install Poppler for PDF rendering. Markdown is scored as plain source text. Images use Poppler for the cover preview. Saved runs include private workspace paths for the native original and cover.

For hosted History, set `PERSONASCORE_API_KEY` to a project-scoped key with read and run grants.
Use `./pscore score submit --file proposal.docx --project PROJECT --card 'scorecard:first-impression@1' --max-scores 2 --output json`.
Without a maximum the terminal asks for approval after displaying the quote. Reuse the printed
`--request-id` after an interruption. Progress goes to stderr and the created run goes to stdout.

With `--project` and the installation database, `score run --file` uses the installation’s configured scanner and publishes the original, scored pages and cover into shared History. A portable `--workspace` uses the local renderer.
