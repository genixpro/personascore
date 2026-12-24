# Public API

A product engineer should be able to score a release candidate from CI, read the evidence and rotate the
credential without stopping the integration. Workspace owners manage credentials under **Workspace → API keys**.
Scoring integrations list current scorecards, quote the page and selected revision IDs, then read the per-card results from one capture. Read access is the default. Editing project data, starting work and creating projects require separate grants.
Workspace reach requires an explicit choice. Human accounts control purchases and key administration.

Start with the [developer quickstart](https://personascore.app/docs/quickstart/) for a runnable website scoring example.
The developer docs are published with the website at `personascore.app/docs/`, with a generated [API reference](https://personascore.app/docs/api/). The app links to them from **API keys** and **Agent connections** in a new tab, and its former guide addresses, `/developers` and `/developers/reference`, redirect there permanently. The app still serves the contract at `/api/v1/openapi.json`. The [versioned OpenAPI contract](../api/v1/openapi.json) defines request and response shapes.
Use the [credential chooser](../README.md#integrate) to select a credential for the workflow.

Every workspace owner can issue keys; there is no enrollment list (owner decision, 2026-12-09, when feature
flags and pilots were removed). Revoking a key disables it on subsequent requests. Track refused requests,
throttling, duplicate submissions and terminal job failures, and check the quickstart, permission matrix,
charge-safe retry and overlapping key rotation as they change.

## Verification

The local pilot exercised owner issuance and revocation from the browser, and the developer guide in light and dark
themes at 390 and 1440 pixels. The website repository now runs each published quickstart code block against a fixture server. The API suite
drives research, grading and capture retrieval with offline doubles. Billing-on and billing-off concurrency cases
check the number of jobs and reservations. Each public route is also exercised with an out-of-scope target.

In production, search application logs for `public_api` and a support request ID. Count 401,
403, 409 and 429 responses by route, and inspect the project job and wallet records for failed operations.


## Identifier cutover

REST v1 returns slugs and semantic IDs in its existing resource identity fields. Existing database IDs
remain valid input. Pass a returned identifier back as-is and use the workspace and project slugs in
their path positions. Paginate with the returned cursor. Keep previously issued quote and retry tokens
unchanged. See [Semantic IDs](semantic-ids.md) for examples and the supported namespaces.

Score run responses list `evaluation_summaries` in the selected scorecard revision order, with
the pinned `revision_number` and a score or error once grading finishes. Fetch a run by ID to
read its full `evaluations`, including criterion results.

### Native document scoring

Use a project-scoped key with read and run permissions. Under `/api/v1/projects/{project_id}`, POST
`/documents` with the filename, byte size, and lowercase SHA-256. An optional `Idempotency-Key` UUID binds
retries to that file. PUT the file bytes to the returned private upload URI using only
`Content-Type: application/octet-stream`. In local development, a null URI selects the authenticated
`/documents/{document_id}/content` route. POST `/documents/{document_id}/complete`, then GET the
document until its state is ready or failed. A ready document reports its page count and evidence ID.
Use `{"kind":"document","document_id":"doc_…"}` as the `scoring_input` when quoting and starting
the score run. Keep the same Judge and scorecard revisions, and submit with the accepted quote ID and
a fresh idempotency key.
GET `/score-runs/{run_id}/cover` returns the retained WebP thumbnail for a website or document run.
The run details expose the ID for `/scoring-evidence/{evidence_id}/pdf`. The document cover and
attachment are available through `/documents/{document_id}/cover` and
`/documents/{document_id}/original`. See the [data lifecycle guide](../operations/data-lifecycle.md)
for preparation, retention and evidence downloads.

MCP exposes begin, complete and status tools plus `quote_document_score` and `start_document_score`.
A host that transfers bytes can read the session URI from the tool result's private metadata. The ordinary
tool content contains the document ID and signed-in browser handoff. Use the same document after checkout or retry.
