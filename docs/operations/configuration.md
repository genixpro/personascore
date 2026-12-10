# Configure Persona Score

Operators configure the API, worker and local product CLI from the same installation settings. Run these commands from the checkout.

```sh
./pscore config init
./pscore config show
./pscore config validate
./pscore doctor
```

`config init` creates `personascore.toml` with the local preset and a commented schema reference. It refuses to overwrite an existing file. `config show` reports the effective value and source of each setting. It reports credential and connection fields as set or unset. `config validate` checks configuration offline. `doctor` also reports which model roles have their required settings. Use `doctor --api` when credentials for a hosted worker are held in a separate environment.

See the [settings reference](settings-reference.md) for section names, environment variables and field descriptions. See [self-hosting](self-hosting.md) for deployment and account setup.
If an installation is already running and a task fails, start with the [operator runbook](troubleshooting.md).

## Set a value

In your installation TOML, use the setting's section and lower-case key.

```toml
[deployment]
deployment_preset = "local"

[records]
data_backend = "sqlite"
sqlite_path = ".local/study.sqlite3"

[web]
pscore_web_port = 5610
```

By default, the source checkout reads `personascore.toml` beside the `pscore` executable. Select another file with `./pscore --config PATH …` or set `PSCORE_CONFIG` to an absolute path in a service environment. File names passed to `pscore --config` resolve from the calling directory. Relative record and artifact paths resolve from the installation root.

For a one-invocation override, use `--set section.key=value` before the command. You can repeat it. Use TOML syntax for booleans and arrays, and quote values for the shell as needed.

```sh
./pscore --config team.toml --set records.data_backend=sqlite config show
./pscore --set web.pscore_web_port=5610 dev
```

The resolver uses this order from highest to lowest:

1. Explicit overrides such as `--set`. The foreground `dev --port` option controls the web port for that launch.
2. Process environment variables such as `DATA_BACKEND`.
3. The selected TOML file.
4. The installation's legacy `.env`.
5. Individual files in the directory named by `PSCORE_SECRETS_DIR`.
6. Deployment preset and compatibility rules, then built-in defaults.

Existing installations can keep their environment and dotenv names. When migrating a setting, check its winning source before and after removing the old assignment. An explicit blank credential in the environment or `.env` still takes precedence over a mounted secret, so remove such assignments when you switch to mounted secrets. Keep credentials out of tracked files and command arguments. Restart services after changing their settings.

## Validate a deployment

Run `pscore config validate --role api` and `pscore config validate --role worker` in the respective configurations. In a built API or worker image, the equivalent is `python -m personascore.general.backend.config_cli validate --role api` or `--role worker`. Use `show` to compare selections with secrets redacted. The API and worker must use the same records database and artifact store. If they are separate processes, use a work backend that delivers jobs across that boundary. The offline checks inspect configuration values without probing services or testing provider credentials.

Under Compose, Docker handles variable interpolation before Persona Score starts. Use Docker's `--env-file` for interpolation inputs such as `POSTGRES_PASSWORD`. `PSCORE_ENV_FILE` controls the runtime service env file. The supplied topology sets PostgreSQL, the database queue, shared local artifacts and capture endpoints explicitly. Those service environment settings take precedence over the application TOML. The container's listening port comes from the hosting platform's `PORT`.

The optional Compose overlay mounts the same installation TOML into both API and worker.

```sh
PSCORE_CONFIG_FILE=./team.toml docker compose -f compose.yaml -f compose.config.yaml up --build -d
```

The isolated capture process only accepts its own settings. Compose supplies `CAPTURE_AUTH_MODE=shared-secret` and the matching worker secret. The Cloud Run deployment uses IAM. For a dedicated TOML file select it explicitly with `PSCORE_CONFIG` in that service and put its settings under `[capture_service]`. Verify it with `pscore --config capture.toml config validate --role capture` in the corresponding secret environment. The document renderer uses its own deployment and sidecar wiring.

CLI login contexts and keychain credentials belong to the CLI user. Workspace Judges and other project selections are saved with workspace records. The browser receives its public configuration from the API.

For unattended `score submit`, provide the project API key through `PERSONASCORE_API_KEY` or a mounted secret. Use `PERSONASCORE_ORIGIN` to select the installation in the environment. To use a file, set `personascore_origin` under `[client]` in a dedicated TOML and select it with `--config`. Use `pscore --config client.toml config show --role client` and `config validate --role client` before submitting. The default client origin is the hosted app.
