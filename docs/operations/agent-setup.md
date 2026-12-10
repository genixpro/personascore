# Set up Persona Score with a coding agent

These instructions are for a coding agent, such as Claude Code, Codex or Gemini CLI, that a person has asked to
set them up with Persona Score. The stable address of this page is https://personascore.app/setup.md.

The goal is a machine where the person's coding agents and the `pscore` CLI both work against their hosted
Persona Score account at https://app.personascore.app. Running the app on the machine itself is optional. Do it
only when the person asks.

## Rules

- The person signs in, creates their account and approves access themselves, in their browser. Never ask for a
  password, and never type one.
- Keep API keys and tokens out of the conversation. Ask the person to save a key themselves, and never ask them to
  paste one into the chat.
- Jobs spend the workspace's credits. Start research, scoring or optimization only when the person asks for it.
- Ask before installing anything that these steps do not name.

## 1. Connect the coding agents to the hosted account

The MCP server is `https://app.personascore.app/api/mcp`. Add it to every coding agent installed on the machine,
at user scope so it is available in every project. Skip agents that are not installed.

```sh
# Claude Code
claude mcp add --transport http --scope user personascore https://app.personascore.app/api/mcp

# Codex
codex mcp add personascore --url https://app.personascore.app/api/mcp

# Gemini CLI
gemini mcp add --transport http --scope user personascore https://app.personascore.app/api/mcp
```

For another agent, add the same URL as a remote HTTP MCP server that signs in with OAuth.

Each agent then needs the person's approval once. Tell them how to start it:

- Claude Code: open `/mcp`, choose `personascore` and authenticate.
- Codex: run `codex mcp login personascore`.
- Gemini CLI: run `/mcp auth personascore`.

The browser opens Persona Score. The person signs in, or creates an account if they have none, then chooses a
project and the permissions the agent gets. To let the agent create projects, they enable workspace-wide access
and project creation. The run permission lets the agent spend credits.

When your own connection is approved, call `get_connection` and tell the person which workspace and project you
can reach. If the tools do not appear, reconnect or refresh the agent's tool list.

## 2. Install the CLI

The CLI runs on macOS and Linux. Download the installer, read it, then run it:

```sh
curl -fsSL https://personascore.app/install.sh -o /tmp/personascore-install.sh
bash /tmp/personascore-install.sh
```

It installs `pscore` to `~/.local/bin` and its source to `~/.local/share/personascore/source`. If the installer
says so, add `~/.local/bin` to the person's `PATH`. Check the install with `pscore --help`.

## 3. Connect the CLI to the same account

`pscore score submit` uploads a local draft to a hosted project and the run appears in the project's History. It
reads a project API key from `PERSONASCORE_API_KEY` or a mounted secret. A dedicated client configuration can select the installation origin. [Configuration guide](configuration.md)

1. Ask the person to open **API keys** in their workspace sidebar at https://app.personascore.app and issue a key
   for the project, with **Read project data and results** and **Start jobs and spend workspace credits**.
2. Ask them to save the one-time value themselves, as `PERSONASCORE_API_KEY` in their shell profile or secret
   manager.
3. In a new shell, check the key without printing it. Use the project slug from the project's page address:

   ```sh
   curl --fail-with-body -sS -o /dev/null -w '%{http_code}\n' \
     -H "Authorization: Bearer $PERSONASCORE_API_KEY" \
     https://app.personascore.app/api/v1/projects/PROJECT
   ```

   `200` means the CLI can reach the project.

To score a draft, run `pscore score submit --file DRAFT --project PROJECT --card SCORECARD`. Without
`--max-scores` it shows the price and asks before it spends credits. The
[CLI guide](../design/cli.md#scoring-a-native-document) has the details.

## 4. Optional: run the app on this machine

Skip this unless the person asked for a locally hosted copy. A local copy keeps its own records, separate from the
hosted account, and its AI features use the person's own model provider credentials.

1. Run `pscore install`. It needs Node 22.12 or later with npm.
2. Follow **Local web app** in `~/.local/share/personascore/source/README.md` for storage and model credentials.
3. Start the app in the background with `pscore dev --detach` and check that it answers at the address it prints,
   http://localhost:5470 by default. `pscore stop` ends it.
4. To connect agents to the local copy, add `http://localhost:5470/api/mcp` under the name `personascore-local`,
   with the same commands as in step 1, and have the person approve each agent the same way.

## 5. Report

Tell the person:

- which agents are connected, and which still wait for their approval;
- whether the CLI is installed and whether its key check returned `200`;
- what is left for them to do;
- one thing to try, such as “Which project can you access, and what do its personas care about?”

For what a connected agent can do, read the developer guide at https://app.personascore.app/developers.
