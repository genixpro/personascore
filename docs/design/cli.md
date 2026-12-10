# Persona Score CLI

A workspace member can manage projects and grade drafts from the terminal with their hosted account.
A developer can grade a build, generate and research personas from a brief, or save the work in a
portable folder. An operator can configure a local installation and start it with `pscore dev`.

Start with [installation](#install-from-the-website), [running with local files](#running-the-cli),
[authoring and improvement](#authoring-and-improvement), [native documents](#scoring-a-native-document),
or [signing in to a hosted installation](#personal-hosted-sessions). For work on the repository itself, see the
[development workflow](../engineering/practices.md).

| Acceptance check | Pass condition |
| --- | --- |
| First command | `pscore --help` points to hosted sign-in and local setup, and groups installation and repository commands. The checkout launcher explains how to install uv when it is missing. |
| Discover a workflow | A signed-out user can read help for hosted actions such as `workspace list`. Action help explains the task and the inputs. |
| Hosted sign-in | Approve the terminal in the browser, read a project from a second CLI process, then disconnect the terminal from account settings and verify that access ends. |
| Select the execution context | Hosted project analysis uses the selected project. A user can explicitly choose a portable invocation or switch to the local context. |
| Hosted scoring | Quote and submit a score against a workspace project, retrieve it by ID, and find the same run in web history. |
| Correct invalid inputs | Configuration and test option errors identify the invalid option. Conflicting hosted score inputs fail before uploads or job creation. |
| Local scoring | Grade a public URL, PDF, or static HTML page using the same criterion validation and repeat aggregation as a web score. |
| Portable inputs | Read JSON and YAML definitions from arbitrary paths and write one structured result to stdout or to an explicit path. |
| Persistent memory | Initialize an explicit folder, create a project, save personas and cards, and retrieve a run and its evidence in a later invocation. |
| Foreground work | Show progress on stderr and return a failing exit status if every scorecard fails. |
| Provider and evidence boundaries | Use the installation's configured model provider, preserve public URL restrictions, and render static HTML with bundled assets only. |
| Inspect an installation | An operator uses `pscore config show` to see effective settings and their sources without exposing credentials. `pscore env` and database reset preview describe the same installation. |
| Configure an installation | An operator can initialize a sectioned TOML file, select it explicitly and check it offline with `pscore config validate` before starting a service. Environment and invocation overrides have the same precedence across entry points. |
| Test a checkout | A contributor can give a test file path relative to their current directory. A profile reports when it selects no tests. |

## Install from the website

The homepage self-hosting section offers a Bash command for a developer or operator using macOS or
Linux. The website redirects `/install.sh` to the [installer](../../personascore/general/developer_cli/src/pscore/install.sh)
on this repository's main branch. Maintain the source revision and SHA-256 pins in that script. A fresh
install must make `~/.local/bin/pscore --help` usable as an ordinary user. A retry must keep the local
configuration and respect any existing command at that path.

```sh
curl -fsSL https://personascore.app/install.sh | bash
```

Rerun the installer to update a hosted CLI. It keeps the previous source at
`~/.local/share/personascore/source.backup-REVISION` and retains sign-in and context selections.
If you also run the local app from the installed source directory, stop the app, back up that directory,
and restore the local settings and data after reinstalling. See the [storage and backup guide](../operations/self-hosting.md#choose-record-storage).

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

Use `pscore` after installing from the website. From a source checkout, use `./pscore` with uv on
`PATH`. Both commands read input paths relative to the calling directory. Run `pscore --help` to
find command groups, `pscore GROUP --help` to list actions, and `pscore GROUP ACTION --help` for
parameters. For local scoring, run `pscore install` and then `pscore doctor` to check model settings.
Model-backed local commands use the provider selected for each task. Grading sends the
PDF and rubric to the judge. Persona generation and research send the brief and persona description
to the analysis model. The GCP deployment can use Vertex application default credentials.

```sh
./pscore scorecard template --out card.yaml
./pscore score run --pdf capture.pdf --scorecard-file card.yaml --output json
./pscore score run --html dist/index.html --scorecard-file card.yaml --out report.json
./pscore persona suggest --product-file brief.yaml --output json
./pscore persona research --product-file brief.yaml --persona buyer.yaml --out research.yaml
```

A portable product definition is an object with `description` and optional `url`, `category`, and `alternatives` fields.
A persona file has `name` and optional `segment`, `description`, `buying_role`, and `default_committee_weight`. This default sets the authoring weight when the persona is added to a committee.
`persona suggest` returns an array of definitions that can be selected individually as input to
`persona add` or `persona research`. `scorecard template` emits a valid editable definition.
`score run` accepts up to 20 cards and PDFs of up to 12 pages and 20 MiB. For URL and HTML capture,
install Chromium with `./pscore install`. The HTML preview uses files in the entry file's directory,
including nested stylesheet, image and font assets. Build interactive pages to static HTML before
using that preview.

The portable JSON report lists `evaluations` in scorecard selection order. Each evaluation includes
the exact `scorecard`, its `scorecard_revision_id` when it was saved, the individual `sample_scores`,
and the `criterion_results` with their evidence and suggested improvements.

```sh
./pscore workspace init ./study
./pscore project create "Pricing page" --workspace-dir ./study --product-file brief.yaml --output json
./pscore persona add buyer.yaml --workspace-dir ./study --project PROJECT_ID
./pscore scorecard add card.yaml --workspace-dir ./study --project PROJECT_ID
./pscore score run --pdf capture.pdf --scorecard-revision CARD_ID --workspace-dir ./study --project PROJECT_ID --output json
./pscore score show RUN_ID --workspace-dir ./study --project PROJECT_ID
```

Workspaces keep versioned JSON records, evidence PDFs, and provider call metadata under
`.personascore/`. The folder can live anywhere. Its owner decides what to include in version control.
Passing `--workspace-dir` explicitly selects this portable format.

### Working with the web installation

Run `pscore context use local` to switch from a hosted account to the local installation. Omit
`--workspace-dir` on persistent commands to read and write the local web application's configured data.
Use the local deployment preset and set `AUTH_DEV_USER` to the developer identity used by the web
app. New projects go in that user's personal workspace. `project list` includes projects from all
their memberships. A project ID supplied to later commands goes through the web membership check.
The API server can be stopped while the command runs.

```sh
./pscore project create "Pricing page" --output json
./pscore project list --output json
./pscore project set-product brief.yaml --project PROJECT_ID
./pscore persona add buyer.yaml --project PROJECT_ID
./pscore scorecard add card.yaml --project PROJECT_ID
./pscore score run --pdf capture.pdf --scorecard-revision CARD_ID --project PROJECT_ID --output json
./pscore score show RUN_ID --project PROJECT_ID --evidence-out graded.pdf --output json
```

A command with `--project` and no directory uses the configured filesystem, SQLite, PostgreSQL, or
MongoDB records and the installation's artifact store. Research, grading, and AI improvements use the
installation's job and credit lifecycle. The CLI waits for the job while the web app can display its
progress. A portable scorecard supplied for persisted grading or an AI improvement is saved as a project
revision so the result can refer to its exact rubric. Repeating the command with identical rubric content in
the same project reuses that revision, including after a credit refusal. An explicit `scorecard add`
creates a new scorecard each time. Omitting both `--project` and `--workspace-dir` on
a command with portable file inputs keeps the one-off, foreground behavior.

## Authoring and improvement

In the local context, use `project analyze URL` to generate a portable product definition and `project set-product FILE`
to accept it in a workspace. In a hosted context, `project analyze URL` starts analysis for the selected
project. Pass `--product-file FILE` to supply a local product definition for a portable analysis.
`project list` discovers saved projects. `persona list`, `persona show`, and `persona research-show` retrieve saved records.
`committee add FILE` accepts a name and a `members` array of objects with a project persona ID
(`persona_id`) and an `authoring_weight` from 0 to 4. This sets the priority of that member’s needs when drafting scorecard criteria. Use `committee edit ID FILE` to apply a partial update.

Use `scorecard draft NAME DESCRIPTION --product-file FILE` for a one-off proposal. In a workspace, select
the project and optionally pass `--committee ID` to author from its personas and grounded research.
Save the proposal explicitly with `scorecard add`. Use `scorecard list` to see stable and revision IDs,
`scorecard show` to read an exact revision, and `scorecard publish-revision` to publish an edit.

```sh
./pscore content-format template hero --out format.yaml
./pscore improve write "Homepage hero" --product-file brief.yaml --format format.yaml \
  --scorecard-file card.yaml --size quick --out improvement.json
```

Use `content-format save` to keep a reusable format in a workspace, then pass its ID with
`improve write --format-id`. An improvement is one of two kinds ([Improve](improve.md)): You revise,
where the team scores each new version of a page, and AI writes, where `improve write` writes and ranks
versions. `improve start NAME STARTING_ID` starts a You revise improvement from a finished score; every
later score of the same page with the same scorecard is a new version of it. `improve list` and
`improve show ID` read both kinds, and `improve decide ID VERSION_ID NOTE` records the team's decision
once. Use the same `score run --subject LABEL` for differently named files that are versions of the same
page.

## Engineering follow-through

The terminal and web surfaces share the model processing for product reads, persona generation and
research, rubric calibration, grading, and AI improvements. The repository layer shares scoped document,
scorecard revision, and improvement state contracts. The installation mode uses the same scoped services as the web application.

## Concurrent development

Developers running agents in several worktrees share the machine’s CPU and memory.
In the terminal, `./pscore test` (including edit and commit profiles) and the backend
coverage stage of `./pscore check` use at most four pytest workers per invocation.
On smaller machines pytest can choose fewer. Set `PYTEST_XDIST_AUTO_NUM_WORKERS=2`
to reduce the count further for a busy machine.
Use `pscore test --part cli PATH` to run a single CLI test file. Paths are relative to the current
directory, and the CLI also accepts paths relative to its suite directory. Use `--profile edit`
or `--profile commit` for changed-file selection and `--profile wide` for fast unit and component
tests across all suites.

## Scoring a native document

Use `./pscore score run --file proposal.docx --scorecard-file card.yaml` for a native draft.
Office, OpenDocument, and UTF-8 text inputs use the pinned Gotenberg LibreOffice image through Docker.
Install Poppler for PDF rendering. Markdown is scored as plain source text. Images use Poppler for the cover preview. Saved runs include private workspace paths for the native original and cover.

For hosted History with a personal session, sign in with `pscore login` and use `pscore score run --file
proposal.docx --project PROJECT --scorecard-revision CARD`. For unattended submissions, set `PERSONASCORE_API_KEY`
to a project-scoped key with read and run grants.
Use `./pscore score submit --file proposal.docx --project PROJECT --scorecard-revision 'scorecard:first-impression@1' --max-credits 2 --output json`.
Without a maximum the terminal asks for approval after displaying the quote. Reuse the printed
`--idempotency-key` after an interruption. Progress goes to stderr and the created run goes to stdout.

With `--project` and the installation database, `score run --file` uses the installation’s configured scanner and publishes the original, scored pages and cover into shared History. A portable `--workspace-dir` uses the local renderer.

## Personal hosted sessions

A workspace member runs `pscore login` and approves the terminal on the signed-in site's
`/cli-login` screen. Approval identifies the account and destination. The browser returns a
single-use code to the terminal's loopback listener. Only that terminal can exchange the code.
Account settings list revocable CLI sessions. Removing a session ends access and refresh.

The active installation supplies project data. Explicit directory workspaces and portable
file-only runs keep their local behavior. Workspace and project choices belong to an installation.
A hosted session sees the user's current memberships and roles, including changes made after login.

### Connect and choose where to work

```sh
pscore login
pscore auth status
pscore workspace list
pscore context use --workspace WORKSPACE
pscore project list
pscore context use --project PROJECT
pscore persona list --output json
pscore score run --scorecard-revision CARD --url https://example.org --max-credits 2
pscore job show JOB
pscore score show RUN --evidence-out capture.pdf --out result.json
```

Use the IDs returned by list commands. Login selects a sole workspace automatically.
For a self-hosted installation, use `pscore login --host https://score.example.org`.
The server's canonical public origin must match the browser origin. HTTP is supported on
loopback for local development. The terminal and the browser must run on the same computer.
The CLI prints the approval URL if the browser does not open automatically.

The operating system credential store holds the tokens. On macOS this is Keychain and on Linux
the CLI needs an unlocked Secret Service or another configured keyring. Non-secret selections
live under `$XDG_CONFIG_HOME/personascore` (normally `~/.config/personascore`).
Run `pscore context list` to see connected installations and `pscore context use local`
to return to direct installation access. In the web app, open the account menu and choose
**Connected terminals** to disconnect a terminal. `pscore logout` disconnects the active terminal.

### Web workflows available from the terminal

| Task in the web app | Hosted CLI commands |
| --- | --- |
| Choose a workspace and open a project | `workspace list`, `project list`, `project show`, `context use` |
| Create a project and maintain its brief | `project create`, `project analyze`, `project product`, `project set-product` |
| Manage personas, research and committees | `persona` and `committee` commands, including `persona add` for a portable file and `persona create` for the researched creation flow |
| Author, revise, archive and restore scorecards | `scorecard` commands, including `draft`, `draft-for-job`, `draft-show`, `create`, `publish-revision` and `archive` |
| Upload a document and retrieve its artifacts | `document upload`, `document show`, `document original`, `document cover` |
| Grade evidence and inspect History | `score run`, `score list`, `score show`, `score evidence`, `job show` |
| Improve content and record a decision | `content-format` and `improve` commands |
| Share, publish, import and review personas | `persona sharing`, `share`, `submit`, `unshare`, `import` and `directory` commands |
| Manage members, roles and invitations | `team show`, `invite`, `role`, `remove`, `revoke`, `invitation` and `join` |
| Configure a workspace Judge and use it for scoring | `judge list`, `judge choices`, `judge preview`, `judge create`, `judge edit` and `score run --judge ID` |
| View balances, price work and buy credits | `billing show`, `billing quote` and `billing checkout`, which opens provider checkout |
| Manage integrations and personal terminals | `api-key`, `agent` and `terminal` commands. `agent consent TICKET` opens the browser for the owner's approval |

Use `pscore GROUP --help` to discover actions before signing in. Hosted action help identifies the
underlying web API method and route. Where offered, `--data FILE` accepts a JSON or YAML request
matching that installation's `/api/docs` reference, and repeatable `--query NAME=VALUE` applies
optional route filters. Use `--output json` for machine-readable stdout. Where an action accepts
`--out FILE`, it writes the result to a file. Progress from jobs goes to stderr.
For example, `pscore team invite teammate@example.org --workspace WORKSPACE` uses the current
account's membership. A workspace owner can create an integration key with
`pscore api-key create --workspace WORKSPACE --data key-settings.yaml --out issued-key.json`.

Score, research and AI improvement commands show the quoted maximum before starting a job.
To publish a portable definition against the current revision, use
`pscore scorecard publish-revision SCORECARD_ID --base-scorecard-revision-id REVISION_ID --scorecard-file card.yaml`.
For a hosted draft, run `scorecard draft-for-job JOB_ID` to get its draft ID, then use `--draft-id DRAFT_ID`
with `publish-revision` in place of the file. To archive a scorecard, pass its stable ID to `scorecard archive`.
Use `--max-credits N` for unattended work. The command reports the run or job immediately.
Use its ID to check progress from another shell. A file upload prints a submission ID.
Repeat the upload with the same file and `--idempotency-key` to reuse its document reservation.

### Self-hosted model selection

An operator can use the same provider-qualified model identifier in the CLI and web worker.
A model setting takes `openai:MODEL`, `anthropic:MODEL`, `gemini:MODEL`, or
`compatible:MODEL` for a configured OpenAI-compatible endpoint. A missing key or endpoint
must identify the missing setting before a request leaves the process. Bare model names
retain their existing routing for saved work and hosted installations. Provider keys belong
to the operator and never appear in the browser configuration.
