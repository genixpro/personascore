# Running your own Persona Score

Use this guide to choose an installation and configure the API and worker. See the
[configuration guide](configuration.md) for TOML setup, source precedence, and offline validation.

Jump to [deployment choices](#compare-installations), [models](#choose-model-access), [sign-in](#choose-sign-in),
[Compose](#run-a-team-installation-on-one-server), [records and backups](#choose-record-storage),
[hosted operations](#operate-a-hosted-instance), or [release checks](#check-a-release). For incidents and
restore drills, see [troubleshooting and recovery](troubleshooting.md). For provider transfers and
retained evidence, see [where Persona Score data goes](data-lifecycle.md).

## Compare installations

| Installation | Models and payment | Sign-in and records | Artifacts, work and capture |
| --- | --- | --- | --- |
| Portable CLI | You configure and pay the provider. Fresh installs use one judge with repeat samples. | No app sign-in. File inputs work on their own, and `--workspace` saves records in the folder you select. | Local files and foreground work. Guarded Chromium captures public URLs. Poppler and Docker handle supported native files. |
| Local web app | You configure and pay the provider. The local preset uses one on-demand Judge with repeat samples. | Loopback development identity and filesystem records by default. | Local artifact directory, in-process queue, and guarded Chromium. Native document intake requires a loopback renderer. |
| Single-server Compose | You configure and pay the provider. The self-hosted preset uses one on-demand Judge with repeat samples. | Local accounts by default or a configured identity provider. Compose sets PostgreSQL. | Shared artifact volume, database-backed queue, and a private capture container. Native document intake requires a separate renderer. |
| Persona Score hosted | Persona Score configures and pays the providers. Workspaces use prepaid scores or starter allowances. Standard uses three models with three samples each. | Firebase sign-in and managed records. | Cloud Storage, Cloud Tasks, and a private Cloud Run capture service. Native document intake has a separate quarantine, scan, and conversion pipeline. |

See the [dated Google Cloud dependency audit](gcp-dependencies.md) for the earlier hosted deployment inspection and the checks that led to the current self-hosted options.

## Choose a runtime

For local scoring, install from a clone or extracted source archive with uv and Node. Run `./pscore install` and see the [worked example](../../examples/landing-page/README.md). The foreground CLI stores optional workspace data in the directory you choose. Exclude its `.personascore/` folder from version control when it contains private briefs or captures.

For the local web interface, run `./pscore dev` after installing from the [README](../../README.md). The local development identity skips interactive authentication. Keep the local instance on your machine. Follow the model access steps below for a fresh installation. The worker sends the captured PDF and grading rubric to the configured providers.

## Choose model access

New local installations set `DEPLOYMENT_PRESET=local`. Supply one of `OPENAI_API_KEY`,
`ANTHROPIC_API_KEY`, or `GEMINI_API_KEY` in the installation environment and restart the app.
If several keys are present, the default analysis model uses OpenAI, then Anthropic, then Gemini.
Run `./pscore doctor` to inspect model selection and configuration requirements without making model calls.
Existing installations opt in by setting the preset explicitly.

Use `MODEL_ANALYSIS`, `MODEL_EXTRACT`, `STANDARD_JUDGE_MODEL`, `MODEL_EMBEDDING` and `IMAGE_GENERATION_MODEL`
to choose models by task. Direct model names use `openai:MODEL`, `anthropic:MODEL`,
`gemini:MODEL` or `compatible:MODEL`. For compatible models set `COMPATIBLE_BASE_URL`
and optionally `COMPATIBLE_API_KEY`. For visual grading the endpoint must accept PDF file inputs
and structured answers. Confirm those capabilities before setting `COMPATIBLE_PDF_INPUT=true`.
Cited research needs both web search and fetch. Select a supporting Gemini or Claude analysis model for that workflow. Embeddings support
OpenAI, compatible endpoints and Gemini. Mount secrets as individual files named for their
settings and export `PSCORE_SECRETS_DIR` to select their directory. Remove the corresponding environment and .env entries so they do not override the mounted value.

The local and self-hosted presets use one on-demand judge with repeated samples. Workspace owners can save variations of that judge. Set `JUDGE_MODELS` to a JSON array of provider-qualified model names to offer additional choices. Model inputs
go to the configured providers. These presets default to `BILLING_MODE=unmetered`; the
operator pays the provider. Legacy installations and the GCP preset keep their prepaid defaults.

## Choose sign-in

| Setting | Operator and browser experience |
| --- | --- |
| `AUTH_MODE=shared_identity` | Open the app on loopback using one persistent identity. `AUTH_DEV_USER` selects its address and keeps existing local workspace membership. To share that identity on a trusted private network, explicitly set `AUTH_ALLOW_PRIVATE_NETWORK=true` and configure the bind address and canonical origin. Everyone with access acts as the same user. |
| `AUTH_MODE=password` | Create each account with `./pscore account create person@example.org`. Verify the address with the account holder before provisioning. Use `./pscore account reset person@example.org` to replace the password and revoke all sessions. Both commands prompt for the password. |
| `AUTH_MODE=oidc` | Set `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` for a confidential client, and a random `OIDC_SESSION_KEY` of at least 32 characters. Set `PUBLIC_ORIGIN` to the canonical browser origin. Register exactly `<PUBLIC_ORIGIN>/api/auth/oidc/callback` and enable authorization code with S256 PKCE and the openid and email scopes. |
| `AUTH_MODE=firebase` | Use the existing Firebase project, web configuration and identity checks. |

A terminal authorized through local or OIDC sign-in shares the lifetime of the approving browser session. Sign-out or password reset revokes its access. Changing sign-in authorities creates distinct identities. Assign workspace memberships to the intended accounts when switching. An email match alone cannot transfer ownership. Use HTTPS for remote team access.

## Run a team installation on one server

1. Create a private `.env` beside `compose.yaml`. Set `POSTGRES_PASSWORD` and `CAPTURE_SHARED_SECRET` to different random hex strings (generate each with `openssl rand -hex 32`). Add the model key and any role-specific model settings. Set `AUTH_MODE=password` or configure OIDC. Compose selects the self-hosted preset and PostgreSQL.
2. Run `docker compose up --build -d`. The app binds to `127.0.0.1:8080`. For a team, put your HTTPS reverse proxy in front of that port and set `PUBLIC_ORIGIN` to the public origin. Set `BIND_ADDRESS` only to intentionally change the published interface.
3. For local password accounts, run `docker compose exec api python -m personascore.general.backend.tenancy.account_cli create person@example.org`. Use `reset` in the same command for recovery.
4. Open the web app, sign in, create a project and select a scorecard. A separate worker consumes persisted deliveries and runs maintenance sweeps. A stopped worker leaves unfinished deliveries eligible for recovery after five minutes. Job deadlines still apply. Inspect `docker compose logs worker` for delivery errors.
5. Back up the PostgreSQL database and the artifacts volume together. The capture container has its own network and receives only its worker authentication secret. URL capture works through the guarded browser. Native document intake requires its own [scanner and renderer deployment](../../ops/document-intake/README.md).

## Choose record storage

Put one of these configurations in the installation’s `.env`, or supply the same environment to the API, worker and CLI. Restart running processes after changing settings.

| Backend | Configuration | Deployment |
| --- | --- | --- |
| Filesystem | `RECORD_STORE_BACKEND=filesystem` and optionally `RECORD_STORE_ROOT=.local/data` | Default for new local clones. One POSIX host with a persistent disk supporting file locks and atomic rename. |
| SQLite | `RECORD_STORE_BACKEND=sqlite` and optionally `SQLITE_PATH=.local/personascore_dev.sqlite3` | One host. The app creates the database and uses WAL journaling. |
| PostgreSQL | `RECORD_STORE_BACKEND=postgresql` and `POSTGRESQL_URL=postgresql://localhost/personascore_dev` | Create the database first, and grant the application role permission to create and update its tables. |
| MongoDB | `RECORD_STORE_BACKEND=mongodb`, `MONGODB_URI=mongodb://localhost:27017`, `MONGODB_DB=personascore_dev` | Use a replica set for transactional team operations. |

For a local MongoDB replica set:

```sh
docker run -d --name personascore-mongo --ulimit nofile=64000:64000 -p 127.0.0.1:27017:27017 mongo:8 --replSet rs0 --bind_ip_all
docker exec personascore-mongo mongosh --eval 'rs.initiate({_id:"rs0",members:[{_id:0,host:"localhost:27017"}]})'
```

The filesystem backend commits a complete snapshot under an interprocess lock. Its cost grows with the size of the installation. SQL stores records individually and indexes tenant and record identifiers. Transactions serialize within one installation. Record storage and artifact storage are separate settings. API and worker processes need the same `ARTIFACT_STORE_ROOT` or GCS bucket.

An explicit backend selection takes precedence. For the naming cutover, use a fresh SQLite path, filesystem root, or database name. Keep the earlier store with its previous release. Use `--workspace-dir` when creating or selecting a portable CLI directory.

Run the repository and API conformance tests against a single backend with
`PSCORE_TEST_RECORD_STORE_BACKEND=filesystem ./pscore test --part backend --tags record_store`.
The historical `mongo` tag selects the shared repository tests. Substitute `sqlite`, `mongodb`, or `postgresql` to
run the same checks. PostgreSQL tests require a disposable `personascore_*` database configured through
`PSCORE_TEST_POSTGRESQL_URL` and permission to create isolated schemas.

Stop writers while taking a coordinated backup of records and artifacts. Copy the filesystem backend's data directory, use SQLite's `.backup` command, use `pg_dump` for PostgreSQL, or use `mongodump` for MongoDB. Restore into a separate location using the same backend, restore the artifacts, and verify a saved project and its evidence before directing clients there.
For Compose, follow the [tested PostgreSQL and artifact restore procedure](troubleshooting.md#back-up-and-rehearse-a-compose-restore).

## Operate a hosted instance

Build the Dockerfile targets `runtime`, `worker`, and `capture` from the same revision. Pin their image digests for promotion and recovery. The API serves the compiled UI. Use HTTPS, your own Firebase project and authorized domain, and a persistent storage backend accessible from both API and worker instances. Configure `RUNTIME_ENVIRONMENT=cloud`, `GCP_PROJECT`, the Firebase web settings, and `PUBLIC_ORIGIN` on the API. Set `CHECKOUT_RETURN_ORIGIN` to your HTTPS UI origin. Keep credentials in the operator's secret manager.

Configure the API and worker with the same database and private file store. For the Google Cloud deployment, set `ARTIFACT_STORE_BACKEND=gcs`, `GCS_BUCKET`, and `TASK_QUEUE_BACKEND=cloud_tasks`; configure the queue, worker job, dispatch identity and region for your own project. Give the API enqueue and file-read access. Give the worker only the storage, model and capture-invocation permissions it needs. The API and worker must agree on the queue and artifact locations.

Run the capture service behind authenticated Cloud Run invocation. Allow only the worker to call it. It runs Chromium with its own public-address proxy inside an isolated container. Give this service no application credentials, private network attachment, database access, or public invoker role. Set the worker's `CAPTURE_ORIGIN` to its authenticated HTTPS service URL. Confirm anonymous invocation is denied before enabling captures. Schedule worker sweeps for interrupted jobs.

Configure provider quotas, a spend alert and an operator-controlled way to stop workers. A project-level allocation or a billing alert on its own is insufficient to enforce a total dollar cap.

## Enable live credit purchases

1. In the activated Stripe account, create a live restricted API key with Checkout Sessions write access and register a live snapshot event endpoint for `checkout.session.completed` at `<PUBLIC_ORIGIN>/api/billing/stripe/webhook`. Use the Stripe API version pinned by the deployed Stripe SDK. The app supplies the USD pack prices when it creates each session.
2. Deploy the updated API and configure one revision with `STRIPE_MODE=live`, the canonical HTTPS `CHECKOUT_RETURN_ORIGIN`, and separate live Secret Manager versions for `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET`. Give the API identity access to those secrets. Keep the existing test credentials for test environments. The production credit ledger carries over when Stripe mode changes.
3. Route traffic to the live revision. Have a workspace owner complete one authorized live purchase and compare the Stripe payment, the webhook delivery and the workspace's resulting balance. Resend the completion event in Stripe and confirm the balance increments only once. Review your existing payment and usage policy before making live purchasing available.

For a temporary payment stop, disable new Checkout sessions and keep processing any already paid live sessions. For example, remove the buy entry point at your ingress while keeping `/api/billing/stripe/webhook` available. Reconcile refunds and disputes in Stripe against the workspace ledger. The app credits completed purchases and currently has no automatic reversal.

## Grant complimentary credits

To offer a one-time signup allowance on a prepaid deployment, set `PERSONAL_STARTER_CREDITS` on the API service to the number of scores, for example `100`. The amount is recorded when a user's personal workspace is created. Existing personal workspaces and team workspaces keep the ordinary starter policy.

For a manual grant, ask the recipient for the workspace ID from their `/w/workspace_…/billing` URL. For a personal grant, use their personal workspace ID. Run the following in the deployment's operator environment with the application image, database settings and database access.

```sh
python -m personascore.general.backend.billing.grant_credits \
  --workspace workspace_abc123 --credits 100 \
  --reference 554eecf0-4b05-4bb4-81b5-747565d3b7ad --reason "Pilot onboarding"
```

Generate a fresh UUID for each grant and save it with the support record. If the execution times out, reuse the same command and UUID. A successful execution reports the workspace, scores and balance after that ledger entry. The recipient sees “Scores granted” in Workspace billing. The internal reason is visible to database operators.

On Cloud Run, the command can run as a private job with the same MongoDB connection secret, database name, VPC settings and image version as the API. Set its command to `python` and supply the following as the job execution arguments. Restrict job execution with overrides to operators authorized to grant scores.

```sh
gcloud run jobs execute personascore-grant-scores --project=YOUR_PROJECT --region=YOUR_REGION --wait \
  --args="-m,personascore.general.backend.billing.grant_credits,--workspace,workspace_abc123,--credits,100,--reference,554eecf0-4b05-4bb4-81b5-747565d3b7ad,--reason,Pilot onboarding"
```

## Check a release

Back up the database and file store together. Restore to a separate installation and verify a saved project's capture and score. Stage the new image digests, verify anonymous workspace access is denied, sign in with a test account, then run a worker job and inspect its stored report. Retain the previous image digests. Check storage compatibility before rolling application code back. Hosted authentication, delivery and billing integrations require independent operator testing.

Review the [operator runbook](troubleshooting.md#deploy-and-roll-back) and [release notes](../releases.md) before promoting a revision.

## Container review for the first source release

The source preview includes the Dockerfile. Official container images are on hold pending base-image remediation. On December 9, 2026, scanning the built Linux amd64 API and worker images reported three critical package/advisory matches in each image, involving Debian libc and SQLite. The capture image had five critical matches. These are scanner matches across installed packages; reachability and available fixes depend on the exact image digest. Build and scan your deployment with current base layers and review outstanding findings before exposing it to users.

## Judge pricing

Workspace owners manage Judges under **Workspace → Judges**. Standard costs one score per completed card. Each custom Judge has one published price per card, rounded to 0.001 score. The scoring form shows the reservation for the full selection. Provider retries use the same slots and price.

Run `./pscore judges benchmark` from the checkout to regenerate the repository price book using the configured OpenAI and Vertex accounts. The command sends synthetic PDFs and the example landing-page rubric through the grading adapters. It incurs provider charges. Repeat `--model` or `--effort` to select a subset, use `--repeats` to change the sample size, and use `--out` for a candidate book. A successful benchmark adds the selected model and effort combinations to the catalog. Review the token rates and measured profiles before committing them. Set `JUDGE_MODELS` to a JSON array of model IDs to limit the deployment’s custom Judge catalog. New models use on-demand grading until their Batch integration is verified.

The weekly worker sweep publishes a single atomic price snapshot from the preceding 28 complete UTC days. The five-criterion reference uses on-demand token rates for both sides of the ratio. A model and effort need at least 30 metered requests across three runs to replace their benchmark measurements. Models that report reasoning separately use a shared visible-output average. Other models use their measured total output. Accepted quotes keep their issued price through settlement.

Deploy the API and workers together before enabling fractional spending. New ledger entries store integer thousandths. Historical whole-score records retain their original meaning. The v1 quote response preserves whole-score ceilings for existing integrations and returns the exact amounts in `maximum_milliscores` and `shortfall_milliscores`.
