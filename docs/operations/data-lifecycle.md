# Where Persona Score data goes

Use this guide to decide what to submit and what an operator needs to back up. It covers application behavior visible in this repository. Hosted backup schedules and provider retention or training policies depend on the deployed configuration and provider account terms.

## What is processed and saved

| Input | Processing | Saved in a project |
| --- | --- | --- |
| Public page for scoring | A guarded browser opens the public URL at the selected viewport. The grading provider receives the captured PDF and the scorecard rubric. | Capture metadata, PDF, extracted visible text, a cover when available, and the evaluation with its scorecard revision. |
| Native document in the web app or hosted CLI | The original goes into quarantine. A separate service scans it and produces a PDF for the grading provider. | The prepared PDF, original, cover, document record, and any result that uses the evidence. |
| Product brief and buyer persona | Research sends the relevant brief and persona context to the selected analysis model. Supported research providers use web search and fetch. | Project and persona records, findings, sources, and any evidence assessments. Explicitly shared or published persona versions follow their own sharing and directory workflow. |
| AI writes improvement | The writing model receives the content format, constraints, goal, and any starting version. Grading checks the written versions against the selected scorecards. | The improvement, its job, and its versions and evaluations. |

See the [capture implementation](../../personascore/sites/backend/capture.py), [document intake](../../ops/document-intake/README.md), [research implementation](../../personascore/personas/backend/research.py), and [improvement service](../../personascore/improvements/backend/routes.py).

## Where records and files live

- **One-off CLI** reads the named local inputs and returns the output to the terminal or an explicit output path. When you pass `--workspace`, the portable workspace keeps records and evidence in its `.personascore/` directory. Whether you save a workspace or use file-only mode, a live grade goes to the configured provider.
- **Local web and self-hosted** store project records in the selected database or filesystem. The artifact store is configured separately. The Compose example uses PostgreSQL and a volume shared by API and worker. Back up both using the [restore runbook](troubleshooting.md#back-up-and-rehearse-a-compose-restore).
- **Hosted** uses the operator's records and artifact stores. Projects and their evidence are scoped to the owning workspace and project. Browser membership, CLI sessions, API keys, and agent connections each enforce their allowed scope. The private capture service receives the URL and viewport. Some batch jobs stage inputs, outputs, or recovery manifests in a configured Cloud Storage bucket or through the model provider's Files API. See the [deployment matrix](self-hosting.md#compare-installations).

## Retention, removal, and export

The document-intake module configures a one-day lifecycle for quarantine objects. The sweeper removes expired preparations, keeps evidence referenced by scoring runs, and checks retained document evidence again on a weekly schedule. The checked-in policy for quarantine does not set a general expiry for scored evidence, website captures, research, application backups, or provider-side copies. See the [quarantine configuration](../../ops/document-intake/main.tf) and [document maintenance](../../personascore/sites/backend/document_maintenance.py).

From a result, open the scored PDF and use **Download original** where a native original is available. For automation, the CLI can save one result and its evidence with `score show --out` and `--evidence-out`. The REST API exposes scoped result, capture, and document endpoints. These operations export individual resources. An operator backup is a separate copy of installation data. See the [CLI guide](../design/cli.md#personal-hosted-sessions) and [OpenAPI contract](../api/v1/openapi.json).

Removing an individual resource, archiving a scorecard, and revoking a credential have different effects. Historical scoring records refer to the revision they used. Credential revocation stops future access through that credential. Before promising a deletion outcome, check the scope of the requested operation, retained evidence, backups, and any provider-side copies.
