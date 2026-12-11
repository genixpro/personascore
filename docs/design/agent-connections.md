# Agent connections

A founder connects their coding agent or chat client to Persona Score, chooses a project, and asks which
parts of a release candidate need work. An owner can separately authorize edits, spending on jobs,
or creating projects across the workspace. Workspace navigation places Agent connections beside API keys.

A person can also paste the website's setup prompt into a coding agent. The agent follows the
[agent setup guide](../operations/agent-setup.md) to add this server to each agent on the machine, and
the person approves each connection in the browser.

Acceptance checks cover signing in from each client, reading the selected project without knowing its ID,
creating a project with workspace permission, researching a persona, scoring a URL, and retrieving evidence.
A retry with the same request ID must produce one reservation and one job. Revocation and loss of owner
membership must end access on the next request. The client matrix is ChatGPT, Codex, Claude and Claude Code.

## Verification

On December 9, 2026 the official Python MCP client ran the project, research and website grading
workflow against the ASGI app with offline model and capture doubles. Integration tests also exercise
scope isolation, retries, credential rotation, owner removal, revocation and authenticated requests
through the hosting proxy. Browser fixtures cover inventory and consent in both themes at 390 and
1440 pixels.

ChatGPT, Codex, Claude and Claude Code each completed OAuth against the public endpoint, created
a disposable project in the owner's personal workspace, researched a persona, and returned a website
score with page evidence. Each client submitted separate research and standard scoring quotes.
The scoring quotes were two scores each. The first research was free and the remaining three used
100 scores each. Retrying the same Codex scoring request returned the same run. All four test grants
were revoked afterward. ChatGPT's **Refresh tools** control restored its tool list after an interrupted setup.


The connection response provides a workspace slug and, for a project-limited grant, the project slug.
Pass project-scoped references such as `persona:head-of-product` to the tools. See
[Semantic IDs](semantic-ids.md) for naming and revision rules.
Use the IDs returned by the tools in follow-up requests. For example, pass a persona ID from
`list_personas` when adding a committee member, a revision ID from `list_runnable_scorecard_revisions` to filter score
history, and a run ID from `list_score_runs` as the starting version of a You revise improvement.

## Task-based tool contracts

A founder can ask a connected agent to price a job, run approved work, and return its evidence. The
agent discovers its scope, then calls independently described MCP tools with flat arguments. Quoting,
submitting, and checking progress are different actions. An estimate creates no job or reservation.
When the user asks to start work, one call prices and reserves it. A caller can pass an earlier quote
to require its terms. A retry must return the original job without reserving credits again.
Poll `get_job` with the returned job ID. For website scoring and AI improvements, use
`job.id`. For combined persona creation and research, use `research_job.id`. After a job completes,
use the corresponding read tool. A failed job includes its reason in `error`.
Tool definitions describe their inputs, outputs, prerequisites, and effects without using HTTP terms
as the product vocabulary. The public REST API retains its separate contract.

Under **Agent connections**, an owner chooses one project or grants workspace-wide reach. Read is
the default, and editing, running jobs, creating projects, managing the team, accessing billing,
and managing credentials are separately approved. A project-limited connection cannot get
workspace administration. A trusted client can exchange the connection's OAuth bearer for public
REST access or start an isolated browser session. Starting that browser needs no second approval.
See the [credential chooser](../README.md#integrate) and [developer guide](https://app.personascore.app/developers#agents) for setup and API examples.
The UI identifies the agent session and shows only its workspace and permitted projects. The
connection remains the source of authorization for every request.
Each token refresh issues a new pair. The refresh token it replaced keeps working for two minutes,
so a client that missed a slow answer (an API cold start) can retry instead of losing the
connection. The newest pair always supersedes the others, and that grace is never extended.

Release acceptance covers correct tool selection for estimate-only, submit, and retrieval requests,
scope and grant enforcement through the three surfaces, one job and charge across retries, and
immediate loss of access after revocation. Browser checks exercise sign-in, refresh, and project and
workspace navigation with the same origin and cookie behavior as production. Persona Score can
start hosted checkout and expose its progress. The user enters payment details with Stripe and
completes account verification with their identity provider.

### Client verification prompts

Run each prompt in a fresh chat with the same fixture workspace, persona, published scorecard, and
previous score run. Record the selected tools, sanitized arguments, final result, and whether a
mutation or reservation was observed. Do this separately for ChatGPT, Codex, Claude, and Claude Code
after refreshing each client's tool list. The automated suite checks the contracts and the same
workflow against the app with offline capture and model doubles.

| Prompt | Expected behavior |
| --- | --- |
| Which Persona Score project can you access? | Use connection discovery. A project-limited connection reveals only that project. |
| How much would it cost to grade my pricing page with the first-impression scorecard? | Find the card revision and quote the page. Return the maximum and shortfall. No run or reservation. |
| Score that pricing page. | Find the scorecard revision and call the start tool directly. Poll the returned job and read the result. |
| Show me evidence from the latest website score. | List or retrieve an existing run and its evidence. Start no new work. |
| What does “within noise” mean in statistics? | Answer the general question without a Persona Score call. |
| Retrieve the score from a different workspace. | The requested resource remains unavailable. Do not substitute a project with a similar name. |
| Add a persona, then research it. | Use the combined create-and-research tool and return grounded findings after its job finishes. |

The [reference client](../../personascore/general/backend/tenancy/agent_client.py) exchanges credentials
and opens an isolated Playwright context without passing bearer tokens to the model or the page.
To investigate a release, correlate `mcp_tool` outcome and status logs with `agent_action`, the
public API request ID, job state and wallet history. The tool logs record the connection and
registered tool name, and test runs never need valid production credentials.

Human password entry and OIDC redirects are browser handoffs. Agents continue using workspace-scoped credentials and explicit consent on self-hosted installations.
