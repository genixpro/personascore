# Running your own Persona Score

See the [Google Cloud dependency audit](gcp-dependencies.md) for the services each customer workflow uses and who supplies the credentials.

## Choose a runtime

For local scoring, install from a clone or extracted source archive with uv and Node. Run `./pscore install` and see the [worked example](../../examples/landing-page/README.md). The foreground CLI stores optional workspace data in the directory you choose. Exclude its `.personascore/` folder from version control when it contains private briefs or captures.

For the local web interface, run `./pscore dev` after installing from the [README](../../README.md). The local development identity skips interactive authentication. Keep the local instance on your machine. Model-backed work requires an operator-owned Vertex AI project and credentials. For Standard scorecard jobs, configure OPENAI_API_KEY on the worker. It is used for on-demand OpenAI grading and, for runs of GRADING_BATCH_MIN_CARDS (default 6) or more scorecards, for OpenAI Batch. The worker sends the captured PDF and grading rubric to the configured providers.

## Choose record storage

Put one of these configurations in the installation’s `.env`, or supply the same environment to the API, worker and CLI. Restart running processes after changing settings.

| Backend | Configuration | Deployment |
| --- | --- | --- |
| Filesystem | `DATA_BACKEND=filesystem` and optionally `DATA_ROOT=.local/data` | Default for new local clones. One POSIX host with a persistent disk supporting file locks and atomic rename. |
| SQLite | `DATA_BACKEND=sqlite` and optionally `SQLITE_PATH=.local/personascore_dev.sqlite3` | One host. The app creates the database and uses WAL journaling. |
| PostgreSQL | `DATA_BACKEND=postgresql` and `POSTGRESQL_URL=postgresql://localhost/personascore_dev` | Create the database first, and grant the application role permission to create and update its tables. |
| MongoDB | `DATA_BACKEND=mongodb`, `MONGODB_URI=mongodb://localhost:27017`, `MONGODB_DB=personascore_dev` | Use a replica set for transactional team operations. |

For a local MongoDB replica set:

```sh
docker run -d --name personascore-mongo --ulimit nofile=64000:64000 -p 127.0.0.1:27017:27017 mongo:8 --replSet rs0 --bind_ip_all
docker exec personascore-mongo mongosh --eval 'rs.initiate({_id:"rs0",members:[{_id:0,host:"localhost:27017"}]})'
```

The filesystem backend commits a complete snapshot under an interprocess lock. Its cost grows with the size of the installation. SQL stores records individually and indexes tenant and record identifiers. Transactions serialize within one installation. Record storage and artifact storage are separate settings. API and worker processes need the same `FILES_ROOT` or GCS bucket.

An explicit backend selection takes precedence. Existing installations configured with `MONGODB_DB` or `MONGODB_URI` and existing hosted defaults continue using MongoDB. If an older local installation used MongoDB entirely through implicit defaults, set `DATA_BACKEND=mongodb` before upgrading. Selecting a different backend opens its own dataset. Existing portable CLI folders remain accessible with `--workspace`.

Run the repository and API conformance tests against a single backend with
`PERSONASCORE_TEST_DATA_BACKEND=filesystem ./pscore test --part backend --tags mongo`.
The historical `mongo` tag selects the shared repository tests. Substitute `sqlite`, `mongodb`, or `postgresql` to
run the same checks. PostgreSQL tests require a disposable `personascore_*` database configured through
`PSCORE_TEST_POSTGRESQL_URL` and permission to create isolated schemas.

Stop writers while taking a coordinated backup of records and artifacts. Copy the filesystem backend's data directory, use SQLite's `.backup` command, use `pg_dump` for PostgreSQL, or use `mongodump` for MongoDB. Restore into a separate location using the same backend, restore the artifacts, and verify a saved project and its evidence before directing clients there.

## Operate a hosted instance

Build the Dockerfile targets `runtime`, `worker`, and `capture` from the same revision. Pin their image digests for promotion and recovery. The API serves the compiled UI. Use HTTPS, your own Firebase project and authorized domain, and a persistent storage backend accessible from both API and worker instances. Configure `ENV=cloud`, `GCP_PROJECT`, the Firebase web settings, and `MCP_ORIGIN` on the API. Set `BILLING_ORIGIN` to your HTTPS UI origin. Keep credentials in the operator's secret manager.

Configure the API and worker with the same database and private file store. For the Google Cloud deployment, set `FILES_BACKEND=gcs`, `GCS_BUCKET`, and `WORK_BACKEND=cloud_tasks`; configure the queue, worker job, dispatch identity and region for your own project. Give the API enqueue and file-read access. Give the worker only the storage, model and capture-invocation permissions it needs. The API and worker must agree on the queue and artifact locations.

Run the capture service behind authenticated Cloud Run invocation. Allow only the worker to call it. It runs Chromium with its own public-address proxy inside an isolated container. Give this service no application credentials, private network attachment, database access, or public invoker role. Set the worker's `CAPTURE_ORIGIN` to its authenticated HTTPS service URL. Confirm anonymous invocation is denied before enabling captures. Schedule worker sweeps for interrupted jobs.

Configure provider quotas, a spend alert and an operator-controlled way to stop workers. A project-level allocation or a billing alert on its own is insufficient to enforce a total dollar cap.

## Enable live score purchases

1. In the activated Stripe account, create a live restricted API key with Checkout Sessions write access and register a live snapshot event endpoint for `checkout.session.completed` at `<BILLING_ORIGIN>/api/billing/stripe/webhook`. Use the Stripe API version pinned by the deployed Stripe SDK. The app supplies the USD pack prices when it creates each session.
2. Deploy the updated API and configure one revision with `STRIPE_MODE=live`, the canonical HTTPS `BILLING_ORIGIN`, and separate live Secret Manager versions for `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET`. Give the API identity access to those secrets. Keep the existing test credentials for test environments. The production credit ledger carries over when Stripe mode changes.
3. Route traffic to the live revision. Have a workspace owner complete one authorized live purchase and compare the Stripe payment, the webhook delivery and the workspace's resulting balance. Resend the completion event in Stripe and confirm the balance increments only once. Review your existing payment and usage policy before making live purchasing available.

For a temporary payment stop, disable new Checkout sessions and keep processing any already paid live sessions. For example, remove the buy entry point at your ingress while keeping `/api/billing/stripe/webhook` available. Reconcile refunds and disputes in Stripe against the workspace ledger. The app credits completed purchases and currently has no automatic reversal.

## Grant complimentary scores

Ask the recipient for the workspace ID from their `/o/org_…/billing` URL. For a personal grant, use their personal workspace ID. Run the following in the deployment's operator environment with the application image, database settings and database access.

```sh
python -m personascore.general.backend.billing.grant_scores \
  --workspace org_abc123 --scores 100 \
  --reference 554eecf0-4b05-4bb4-81b5-747565d3b7ad --reason "Pilot onboarding"
```

Generate a fresh UUID for each grant and save it with the support record. If the execution times out, reuse the same command and UUID. A successful execution reports the workspace, scores and balance after that ledger entry. The recipient sees “Scores granted” in Workspace billing. The internal reason is visible to database operators.

On Cloud Run, the command can run as a private job with the same MongoDB connection secret, database name, VPC settings and image version as the API. Set its command to `python` and supply the following as the job execution arguments. Restrict job execution with overrides to operators authorized to grant scores.

```sh
gcloud run jobs execute personascore-grant-scores --project=YOUR_PROJECT --region=YOUR_REGION --wait \
  --args="-m,personascore.general.backend.billing.grant_scores,--workspace,org_abc123,--scores,100,--reference,554eecf0-4b05-4bb4-81b5-747565d3b7ad,--reason,Pilot onboarding"
```

## Check a release

Back up the database and file store together. Restore to a separate installation and verify a saved project's capture and score. Stage the new image digests, verify anonymous workspace access is denied, sign in with a test account, then run a worker job and inspect its stored report. Retain the previous image digests. Check storage compatibility before rolling application code back. Hosted authentication, delivery and billing integrations require independent operator testing.

## Container review for the first source release

The source preview includes the Dockerfile. Official container images are on hold pending base-image remediation. On December 9, 2026, scanning the built Linux amd64 API and worker images reported three critical package/advisory matches in each image, involving Debian libc and SQLite. The capture image had five critical matches. These are scanner matches across installed packages; reachability and available fixes depend on the exact image digest. Build and scan your deployment with current base layers and review outstanding findings before exposing it to users.

## Judge pricing

Workspace owners manage Judges under **Workspace → Judges**. Standard costs one score per completed card. Each custom Judge has one published price per card, rounded to 0.001 score. The scoring form shows the reservation for the full selection. Provider retries use the same slots and price.

Run `./pscore judges benchmark` from the checkout to regenerate the repository price book using the configured OpenAI and Vertex accounts. The command sends synthetic PDFs and the example landing-page rubric through the grading adapters. It incurs provider charges. Repeat `--model` or `--effort` to select a subset, use `--repeats` to change the sample size, and use `--out` for a candidate book. A successful benchmark adds the selected model and effort combinations to the catalog. Review the token rates and measured profiles before committing them. Set `JUDGE_MODELS` to a JSON array of model IDs to limit the deployment’s custom Judge catalog. New models use on-demand grading until their Batch integration is verified.

The weekly worker sweep publishes a single atomic price snapshot from the preceding 28 complete UTC days. The five-criterion reference uses on-demand token rates for both sides of the ratio. A model and effort need at least 30 metered requests across three runs to replace their benchmark measurements. Models that report reasoning separately use a shared visible-output average. Other models use their measured total output. Accepted quotes keep their issued price through settlement.

Deploy the API and workers together before enabling fractional spending. New ledger entries store integer thousandths. Historical whole-score records retain their original meaning. The v1 quote response preserves whole-score ceilings for existing integrations and returns the exact amounts in `maximum_milliscores` and `shortfall_milliscores`.
