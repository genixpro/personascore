# Domain vocabulary

A founder creates a project in a workspace, uses a buyer persona or committee to inform a scorecard, and scores a page or document with a Judge. A developer and a connected agent can follow the same workflow and reuse the identifiers returned by each interface. A workspace owner sees the charge in Billing & usage and controls which projects and actions an integration can reach.

| Concept | Meaning |
| --- | --- |
| Workspace | Owns projects, access and billing. Team is the workspace's members and invitations. |
| Scorecard | An entry in the project's scorecard library. A scorecard revision is an immutable definition. |
| Authoring source | The persona or committee that informs the criteria. The editor labels this **Based on**. |
| Judge | A selectable grading configuration with one or more model entries. A sample is one complete grading by a model entry. |
| Score run | Applies one or more exact scorecard revisions to one input. Each revision produces a scorecard evaluation, including criterion results. A score is on the 0–100 scale. |
| Scoring input and evidence | The input is a web page or an immutable document. The evidence is the PDF and related artifacts used for scoring. A web capture produces evidence from a browser. |
| Job, task and task delivery | A job reports progress. A task dispatches work. A task delivery is a worker's lease on that message. |
| Credit | The billing unit. Quotes price the work, reservations hold credits, and settlements record the final charge. |
| Improvement | One effort to make a page or piece of content better, under **Improve**. **You revise**: the team scores each new version and the app says whether the change is beyond noise. **AI writes**: the app writes and judges versions in rounds. Either kind holds versions and records one decision naming the version kept. |

Workspace management stays in Workspace navigation. Scorecards, their revisions and score history stay in the project. A run pins its revisions and Judge so the result can be read after either is edited. Use **judge agreement** for repeatability, **observed range** for the bounds of the samples, and **research confidence** for the assessment of research evidence.

## Acceptance checks

- An owner can create a workspace project, sign in through the CLI, approve an agent connection, and grant access to that same workspace or project. Requests outside the grant remain unavailable.
- A founder can publish a revision and run it by its exact identity. The previous revision and its results remain readable when they publish another revision or archive the scorecard.
- REST, MCP and CLI callers can tell a quote, job, score run, scorecard evaluation, and document from their returned identifiers. Retrying a paid operation yields the same job and one reservation.
- A fractional credit amount has the same value in every transport and in the workspace ledger. The provider charge calculation and score calculation use their separate units.
- Web pages and native documents both produce retrievable scoring evidence. Document status and run history show the native filename. Browser capture details describe web inputs.
- The operator can bootstrap a fresh installation, validate the API and worker settings, and run the same workflow on each supported record backend.
