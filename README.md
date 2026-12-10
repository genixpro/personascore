<p align="center">
  <a href="https://personascore.app"><img src="docs/images/social-preview.png" alt="Persona Score: know how it lands before you hit send" width="100%"></a>
</p>

<p align="center">
  <a href="https://personascore.app"><b>Website</b></a> ·
  <a href="https://app.personascore.app"><b>Open the app</b></a> ·
  <a href="examples/landing-page/README.md">Worked example</a> ·
  <a href="docs/design/cli.md">CLI guide</a> ·
  <a href="docs/operations/self-hosting.md">Self-hosting</a> ·
  <a href="https://bradleyarsenault.me/">Author</a>
</p>

<p align="center">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-046653"></a>
  <a href="https://github.com/genixpro/personascore/actions/workflows/check.yml"><img alt="Checks" src="https://github.com/genixpro/personascore/actions/workflows/check.yml/badge.svg"></a>
  <img alt="Python 3.13" src="https://img.shields.io/badge/python-3.13-046653">
  <img alt="React" src="https://img.shields.io/badge/web-React%2019-046653">
  <img alt="MCP server" src="https://img.shields.io/badge/agents-MCP-046653">
  <a href="https://github.com/genixpro/personascore/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/genixpro/personascore?style=social"></a>
</p>

# Persona Score

**See how your buyers will react to a landing page, email or pitch before you send it.**

Persona Score researches the people who buy from you, turns them into buyer personas, and has each persona grade your work against an explicit scorecard. Every grade comes with the evidence behind it, a concrete fix, and the range across repeated judgments, so you can tell a real improvement from noise. Improve then compares each new version with the one before, whether you revise it yourself or AI writes it.

Use the hosted app at **[personascore.app](https://personascore.app)**, connect your AI agent over MCP, or run everything locally from this repository.

Find a guide by task in the [documentation index](docs/README.md).

## Why Persona Score

Writing a page now takes minutes. Knowing how customers will react still takes weeks, or a leap of faith.

|                                   | Guessing | Asking a chatbot | Customer interviews | **Persona Score** |
| --------------------------------- | :------: | :--------------: | :-----------------: | :---------------: |
| Fast                              |    ✓     |        ✓         |                     |       **✓**       |
| Based on real research            |          |                  |          ✓          |       **✓**       |
| Shows the range between grades    |          |                  |                     |       **✓**       |
| Makes your draft better           |          |    Sometimes     |                     |       **✓**       |

## How it works

1. **Research your customers.** Give it your website. Persona Score researches your market and builds a persona for each kind of buyer. Every need and worry links to its source. Add your own interview and sales notes.
2. **Predict the reaction.** Judge models grade your page, email or idea out of 100 against a scorecard you control. The report shows the evidence, suggested fixes and the spread across repeated grades. The hosted Standard Judge uses three models. The local and self-hosted presets use one model by default.
3. **Make it land.** Improve compares your revisions, or AI writes alternatives, scores each against the same criteria, and tells you when a difference is larger than the noise. You decide what ships.

<table>
  <tr>
    <td width="50%"><img src="docs/images/scorecard.png" alt="A scorecard with evidence, a suggested fix and the range for each criterion"></td>
    <td width="50%"><img src="docs/images/optimizer.png" alt="An AI improvement's best version, scored 30 points above the original"></td>
  </tr>
  <tr>
    <td align="center"><b>Scorecards</b>: evidence, fixes and ranges per criterion</td>
    <td align="center"><b>Improve</b>: new versions, scored until one lands</td>
  </tr>
</table>

### What you can score

- **Homepages and pricing pages**: find out what turns visitors away.
- **Ads, emails and posts**: pick the version that lands before you spend.
- **Feature ideas**: rank what to build next by what your customers need most.
- **Competitors**: see where you win and where they do.
- **Anything your AI writes**: check drafts before they reach a customer.

### For AI agents and developers

Let your coding agent or chat assistant score and improve its own drafts with your personas. Persona Score exposes a remote **MCP server** and a versioned **REST API**, with scoped permissions and spending approval.

```sh
# Claude Code
claude mcp add --transport http personascore https://app.personascore.app/api/mcp

# Codex
codex mcp add personascore --url https://app.personascore.app/api/mcp
```

ChatGPT and Claude connect to the same endpoint. To have a coding agent connect itself, install the CLI and link both to your account, give it the [agent setup guide](docs/operations/agent-setup.md). For REST, start with the [developer quickstart](https://app.personascore.app/developers#score) and the [OpenAPI schema](docs/api/v1/openapi.json). The [agent connection design](docs/design/agent-connections.md) and [public API design](docs/design/public-api.md) describe the contracts.

## Quick start

### Hosted

Sign up at **[app.personascore.app](https://app.personascore.app)** and follow [your first project](docs/guides/first-project.md) from buyer research to scoring and comparing a revision.

### Hosted CLI

On macOS or Linux, install the CLI, sign in to the same account in your browser, and list your workspaces.

```sh
curl -fsSL https://personascore.app/install.sh | bash
export PATH="$HOME/.local/bin:$PATH"
pscore login
pscore auth status
pscore workspace list
```

If you belong to several workspaces, select one with `pscore context use --workspace WORKSPACE`,
then run `pscore project list`. From a source checkout, use the same commands with `./pscore`.
See the [hosted CLI guide](docs/design/cli.md#personal-hosted-sessions) for other workflows.

### Local CLI

Install Git, [uv](https://docs.astral.sh/uv/), and Node 22.12 or later with npm. On Linux, see the [CLI guide](docs/design/cli.md#install-from-the-website) for browser prerequisites. From a fresh clone, generate a rubric and read a saved example without model credentials.

```sh
git clone https://github.com/genixpro/personascore.git
cd personascore
./pscore install
mkdir -p .local
./pscore scorecard template --out .local/first-scorecard.yaml
cat examples/landing-page/report.json
```

`./pscore install` creates `.env` and installs the Python dependencies, web toolchain and Playwright browser. An extracted source archive works as well. At this point you have an editable rubric and can inspect the fixture report, which used offline model responses.

**Optional live grade.** Set one of `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `GEMINI_API_KEY` in the checkout's `.env`. Run `./pscore doctor` and check that the grading role is ready. A compatible model endpoint must support PDF inputs and structured answers. See [model access](docs/operations/self-hosting.md#choose-model-access) for that configuration.

```sh
./pscore score run --html examples/landing-page/index.html \
  --scorecard-file examples/landing-page/card.yaml --out .local/first-grade.json
```

The live command sends the capture and rubric to the configured provider and uses that account's quota. Open `.local/first-grade.json` to inspect the result. See the [worked example](examples/landing-page/README.md) for how to read it and the [CLI guide](docs/design/cli.md#scoring-a-native-document) for native files.

### Local web app

Use `./pscore config show` to inspect the effective installation or `./pscore config init` to start a TOML configuration. See the [configuration guide](docs/operations/configuration.md) for overrides, validation and settings.

After `./pscore install`, run `./pscore dev`. A new checkout saves records in `.local/data` and artifacts in `.local/files`. The API, worker and local CLI share those records. To use SQLite, PostgreSQL, or MongoDB, choose a backend in `.env` before starting the app. See the [storage configuration and backup guide](docs/operations/self-hosting.md#choose-record-storage).

Open the URL the command prints (default http://localhost:5470). Local development signs in as the configured development identity. Use `./pscore dev --port 5600` to choose the web port for one session. The included Claude preview configuration chooses a free port for each checkout.

### Self-hosting

The Dockerfile builds `runtime`, `worker` and `capture` targets. The [operator guide](docs/operations/self-hosting.md) covers authentication, storage, queues, the isolated capture service, spend controls and release checks.

## Architecture

| Area | Stack |
| --- | --- |
| API and worker | Python 3.13, FastAPI, Pydantic AI, configurable record storage |
| Web app | React 19, React Aria, TanStack Query, Vite |
| Models | Provider-qualified models for local and self-hosted installations. Hosted Standard uses Vertex AI and OpenAI, with Batch APIs for large runs. |
| Page capture | Playwright Chromium in an isolated service behind a public-network proxy |
| Integrations | Remote MCP server with OAuth, versioned REST API, API keys |

Source is organized by domain and then layer under [`personascore/`](personascore): `personas` (research, sharing, directory), `sites` (capture), `scorecards` and `improvements` (grading, revisions and AI-written versions), `insights` (the project overview, which summarizes them), `workspace` (projects and access) and `general` (auth, storage, models, jobs, the API and the web shell). See the [product overview](docs/design/v1.md) and the [scoring architecture map](docs/engineering/architecture.md).

## Develop

```sh
./pscore test --profile edit     # fast feedback while editing
./pscore format                  # house format and safe lint fixes
./pscore check                   # lint and all tests, before every commit
./pscore check --snapshots       # plus the visual gate for UI changes
```

Tests live beside the code they exercise and run without live model calls. Read [contributing](CONTRIBUTING.md) and the [engineering practices](docs/engineering/practices.md) before changing the app. Report vulnerabilities privately as described in [security](SECURITY.md).

## Contributing

Ideas, bug reports and patches are welcome. Open an [issue](https://github.com/genixpro/personascore/issues) with the command or screen, the version and a small synthetic input. The project uses trunk-based development with pull requests disabled; [CONTRIBUTING.md](CONTRIBUTING.md) explains how to submit a patch or request write access.

If Persona Score is useful to you, a ⭐ helps other people find it.

## License and brand

The original core software is licensed under [MIT](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md). The Persona Score name, dial logo and social avatars are covered by the [brand policy](TRADEMARKS.md).

Persona Score is built and maintained by [Bradley Arsenault](https://bradleyarsenault.me/). The official hosted service is at [personascore.app](https://personascore.app).
