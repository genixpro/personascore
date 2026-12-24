# Diagnose and recover a self-hosted installation

Use this runbook for the [single-server Compose installation](self-hosting.md#run-a-team-installation-on-one-server). Run Compose commands from the checkout with the same project name, Compose files, and environment file you used at startup. If you deploy with Cloud Tasks or Cloud Run, use the equivalent service and delivery logs for that installation. Use the active job ID, project, and timestamp to correlate errors.

## A job stays queued or running

1. Check the job's stage and error in the app. A hosted Standard batch can take hours. Look for a failed or expired job before starting another run.
2. Run `docker compose ps` and `docker compose logs --tail 100 api worker db`. If the worker is stopped, start it with `docker compose up -d worker`. An unclaimed delivery remains in PostgreSQL. An interrupted claim becomes eligible again after its lease expires, subject to the job deadline.
3. Compare the API and worker selections using [role-specific configuration checks](configuration.md#validate-a-deployment). They must share the records database and artifact store. Compose uses the database queue, while a hosted GCP deployment uses Cloud Tasks. Check delivery errors before starting a fresh job. A caller retrying an uncertain API submission should reuse its original idempotency key and request body.

## Capture or document preparation fails

For a website, check the submitted URL and its redirects first. Use a publicly reachable page. Inspect the worker and capture logs with `docker compose logs --tail 100 worker capture`. Check that the private capture service is running and that its shared secret matches the worker's setting. Publish a reachable copy if the page needs authentication or blocks automated capture.

Native document intake uses its own scanner and renderer. When the **Document** option is missing, verify intake is configured for the installation. When an upload failed, check the document's status for size, format, scan, or conversion errors. Review renderer invoker permissions and signature freshness in the [document intake runbook](../../ops/document-intake/README.md). Foreground CLI scoring can render supported local files without enabling web intake. See the [native document CLI guide](../design/cli.md#scoring-a-native-document).

## The model is unavailable

Use `./pscore doctor` in a checkout or validate the worker role in its actual container, as described in [configuration](configuration.md#validate-a-deployment). Check the winning settings and the role required by the failed task. A grading model needs PDF inputs and structured output. Research, calibration, and artwork have different requirements. Configuration checks run offline. Use a small synthetic run to confirm provider connectivity and permissions when authorized.

## Sign-in fails after deployment

Check the effective sign-in mode and canonical origin. For local accounts, confirm the account was provisioned in the same records database. A password reset revokes existing sessions. For OIDC, check the issuer, client ID, secret, and registered callback against the canonical HTTPS origin. See [sign-in configuration](self-hosting.md#choose-sign-in). Changing authorities creates distinct identities. Arrange workspace membership for the new identities before switching. Matching email addresses alone leave ownership with the old identity.

## Back up and rehearse a Compose restore

Before taking a backup, save the deployed API and worker image digests, Compose inputs and secret references in your operator records. Pick a time to stop writes. Keep the backup private because the database contains application records and authentication data and the archive includes private evidence.

Run this on the source installation. Choose a new backup directory each time. Check the exit status of each command before continuing.

```sh
umask 077
mkdir -p .local
backup=$(mktemp -d ./.local/personascore-backup.XXXXXXXX)
docker compose stop api worker
docker compose exec -T db pg_dump -U personascore -d personascore -Fc > "$backup/records.dump"
docker compose run --rm -T --no-deps api tar -C /var/lib/personascore/files -czf - . > "$backup/artifacts.tar.gz"
```

After both archives are saved, restart the source with `docker compose up -d api worker`. If a backup command fails, keep that backup out of rotation and resume service when you finish the attempt.

Rehearse with a separate Compose project and empty volumes. Create a private `.env.restore` with `AUTH_MODE=password` for a local-account installation, new PostgreSQL and capture secrets, `PORT=8081`, and `PUBLIC_ORIGIN=http://localhost:8081`. Omit model keys and payment credentials for a read-only rehearsal. Keep the loopback bind and route no live traffic or jobs there. For OIDC or Firebase, configure an isolated browser origin accepted by the identity provider and use an account whose membership exists in the backup. Build the API from the backed-up revision or use its saved image before restoring.

```sh
restore() {
  PSCORE_ENV_FILE=./.env.restore docker compose --env-file ./.env.restore -p personascore-restore "$@"
}

restore build api
restore up -d --wait db
restore exec -T db pg_restore --exit-on-error --no-owner -U personascore -d personascore < "$backup/records.dump"
restore run --rm -T --no-deps api tar -C /var/lib/personascore/files -xzf - < "$backup/artifacts.tar.gz"
restore up -d --no-build api
```

At `http://localhost:8081`, sign in to the rehearsal and open a known project and a completed result in its scorecard's **History**. Open the captured PDF and compare it with the original backup evidence. Check that a signed-out session cannot open the project. When finished, `restore down` stops the rehearsal and retains its volumes. Repeat with fresh rehearsal volumes if a restore fails partway.

## Deploy and roll back

Test the intended API and worker versions together on a restored copy. Check sign-in, an existing result and its artifacts, and a small authorized job before promoting. Keep the previous image digests and coordinated backup. Confirm that the previous version can read the new record format before switching binaries back. A full data restore also rolls back new writes, so reconcile them before reopening an installation. Changing the records backend selects a different dataset. Use an explicit data migration if records must move between engines.

## Redraw the shared directory's portraits

Portraits in the shared directory drawn before the [current recipe](../design/persona-portraits.md) show only a
head and look alike. One command redraws them. Run it once per installation, after the API and worker run a version
that contains it. It needs the application image, the database settings, and credentials for the analysis and image
models. Each portrait makes three image requests and up to six grading requests from this installation's account,
about $0.30 and 100 seconds on the default models.

List what would be redrawn. This changes nothing and makes no model request.

```sh
python -m personascore.scorecards.backend.portrait_backfill
```

Redraw a first small batch and look at the result in the directory before continuing.

```sh
python -m personascore.scorecards.backend.portrait_backfill --apply --limit 3
```

Repeat with a larger `--limit` until the listing run reports `Pending at start: 0`. A listing is pending until its
portrait carries a head crop, so a re-run continues where the last one stopped and a failed drawing is retried. To
redo one portrait that came out badly, name it; the id is in the listing run and in the directory URL.

```sh
python -m personascore.scorecards.backend.portrait_backfill --apply --listing listing_abc123
```

Listings are drawn one at a time, so size `--limit` to the execution's timeout: five fit in ten minutes.
On Cloud Run, run it as a job with the worker's image, service account, model settings, database secret and VPC
settings, with `python` as its command.

```sh
gcloud run jobs execute YOUR_WORKER_JOB --project=YOUR_PROJECT --region=YOUR_REGION --wait \
  --args="-m,personascore.scorecards.backend.portrait_backfill,--apply,--limit,10"
```

The earlier pictures are not kept by the command. Take the usual database backup first if you may want them back.
Each redrawn listing gets a new version: a scorecard that pinned the earlier version shows that source's initials
instead of its picture, and personas already copied into projects keep the portrait they were copied with.
