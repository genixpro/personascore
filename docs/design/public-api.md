# Public API

A product engineer should be able to score a release candidate from CI, read the evidence and rotate the
credential without stopping the integration. Workspace owners manage credentials under **Workspace → API keys**.
Scoring integrations list current scorecards, quote the page and selected revision IDs, then read the per-card results from one capture. Read access is the default. Editing project data, starting work and creating projects require separate grants.
Workspace reach requires an explicit choice. Human accounts control purchases and key administration.

Start with the [developer quickstart](https://app.personascore.app/developers#score) for a runnable website scoring example. The [versioned OpenAPI contract](../api/v1/openapi.json) defines request and response shapes.
Use the [credential chooser](../README.md#integrate) to select a credential for the workflow.

Every workspace owner can issue keys; there is no enrollment list (owner decision, 2026-12-09, when feature
flags and pilots were removed). Revoking a key disables it on subsequent requests. Track refused requests,
throttling, duplicate submissions and terminal job failures, and check the quickstart, permission matrix,
charge-safe retry and overlapping key rotation as they change.

## Verification

The local pilot exercised owner issuance and revocation from the browser, the developer guide in light and dark
themes at 390 and 1440 pixels, and each published quickstart code block against a fixture server. The API suite
drives research, grading and capture retrieval with offline doubles. Billing-on and billing-off concurrency cases
check the number of jobs and reservations. Each public route is also exercised with an out-of-scope target.

In production, search application logs for `public_api` and a support request ID. Count 401,
403, 409 and 429 responses by route, and inspect the project job and wallet records for failed operations.


## Identifier cutover

REST v1 returns slugs and semantic IDs in its existing resource identity fields. Existing database IDs
remain valid input. Pass a returned identifier back as-is and use the workspace and project slugs in
their path positions. Paginate with the returned cursor. Keep previously issued quote and retry tokens
unchanged. See [Semantic IDs](semantic-ids.md) for examples and the supported namespaces.

### Native document scoring

Use a project-scoped key with read and run permissions. Under `/api/v1/projects/{project_id}`, POST
`/documents` with the filename, byte size, and lowercase SHA-256. An optional `Idempotency-Key` UUID binds
retries to that file. PUT the file bytes to the returned private upload URI using only
`Content-Type: application/octet-stream`. In local development, a null URI selects the authenticated
`/documents/{id}/content` route. POST `/documents/{id}/complete`, then GET `/documents/{id}` until ready
or failed. Price the version through `/quotes` with its ID as the score subject. Submit `/score-runs`
with `document_id`, the same tier and card revisions, the approved quote ID, and a fresh idempotency key.
GET `/score-runs/{run_id}/cover` returns the retained WebP thumbnail for a website or document run.
The run details expose the PDF evidence. The document cover and attachment are available through
`/documents/{id}/cover` and `/documents/{id}/original`. See the [data lifecycle guide](../operations/data-lifecycle.md)
for preparation, retention and evidence downloads.

MCP exposes begin, complete and status tools plus `quote_document_score` and `start_document_score`.
A host that transfers bytes can read the session URI from the tool result's private metadata. The ordinary
tool content contains the version ID and signed-in browser handoff. Use the same document after checkout or retry.
