# Deployment

## Cloudera AMP (Workbench)

Requirements: a Python 3.11+ runtime (JupyterLab Standard), 2 vCPU / 8 GiB for the
application, about 2 GB of project disk. No GPU is needed: inference is a remote endpoint.

The AMP has two parts:

1. **One setup job**, *Set up Semantic Forge* (`amp/setup.py`). It starts one session and runs the three steps below in order.
   It stops at the first failure with that step's message. Rerun it from the Jobs page: every step is idempotent.
2. **The application.**

| Step | Script | What it does |
|---|---|---|
| 1 | `amp/0_check_runtime.py` | checks the Python version, disk space and that the prebuilt UI is present; detects the package source (bundled wheelhouse, uploaded `wheelhouse*.zip`, `PIP_INDEX_URL` mirror, or pypi.org) and verifies a wheelhouse before installing |
| 2 | `amp/1_install_dependencies.py` | `pip install -r backend/requirements.lock` from that source (`--no-index` for a wheelhouse), then the app; skipped when unchanged |
| 3 | `amp/2_initialize.py` | app database migrations, Helios registry and artifact directories, demo pack (demo mode only, once), Helios health |
| app | `amp/launch_app.py` | applies the enterprise CA bundle, then serves on `CDSW_APP_PORT` (bound to 127.0.0.1) |

One job means one session start. This avoids the Workbench `DEADLINE_EXCEEDED` timeouts that several back-to-back job
starts can hit on a busy or freshly provisioned cluster. If the AMP still reports a timeout, open the job's run history:
the job usually finished anyway, and **Retry** completes the AMP.

All state is stored under `$CDSW_PROJECT_DIR/semantic-forge-data`, so it survives application restarts.

### Demo mode vs. enterprise mode

| | Demo (`SF_MODE=demo`, default) | Enterprise (`SF_MODE=enterprise`) |
|---|---|---|
| Sign-in | `local` allowed (one admin user) | `proxy_header` or `jwt` required |
| Secrets | generated local key if `SF_SECRET_KEY` is unset (with a warning) | `SF_SECRET_KEY` required |
| Data | DuckDB demo packs allowed under service identity | only caller-identity connections (`impersonate`, `token`) run user queries |
| Start-up | always starts | refuses to start with an insecure configuration |

### Enterprise checklist

1. Generate a key and store it as a project environment variable or secret:
   `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'` → `SF_SECRET_KEY`.
2. `SF_ADMIN_USERS=alice,bob`.
3. Sign-in. Use one of:
   - `SF_AUTH_MODE=proxy_header`, `SF_TRUSTED_USER_HEADER=<header your Workbench or gateway sets>` and,
     when possible, `SF_TRUSTED_PROXY_SECRET`. Before relying on this, verify on your Workbench
     version which header the application proxy sends (see [troubleshooting](troubleshooting.md#who-am-i)).
   - `SF_AUTH_MODE=jwt`, `SF_JWT_JWKS_URL`, `SF_JWT_ISSUER`, `SF_JWT_AUDIENCE`.
4. Impala: Admin → Impala. Caller identity defaults to `impersonate`.
   The workload user needs Impala delegation (proxy user) rights. Use the **Impala → Test
   connection** button: it verifies `EFFECTIVE_USER()` matches the signed-in user.
5. `SF_MODE=enterprise`, then restart the application.

### Switching to PostgreSQL

Set `SF_DATABASE_URL` for the application database and `registry_url` (UI or
`HELIOS_REGISTRY_URL`) for Helios's registry. Run Helios's `registry upgrade` once. Use
shared object storage for artifacts (`artifact_storage.location`). A local directory is
for single-instance deployments only.

## Air-gapped installation

See **[Air-gapped installation](airgapped.md)**. In short: run `PYTHON=python3.11 offline/make_release.sh` on a connected machine,
or download the release archive that the `air-gap release` workflow attaches to a GitHub tag. Transfer the one archive, and import it as an
AMP from your internal Git server or upload it. The AMP finds the bundled packages, verifies them and installs with no network and no settings.

## Backup and restore

- **Backup:** Governance → Backup and retention, `POST /api/governance/backup` (admin), or `semantic-forge backup`.
  It writes a zip with a SHA-256 manifest containing:
  - the application database, copied with SQLite's online backup API;
  - the document index;
  - the Helios registry and published artifacts.
- **Secrets:** they stay encrypted. Restoring them needs the same `SF_SECRET_KEY`.
- **PostgreSQL:** back up the application database with `pg_dump`. The zip notes that it was left out.
- **Restore:** run it with the application stopped: `semantic-forge restore <zip>`. The archive is verified first. Existing data is moved to
  `pre-restore-<time>/` only with `--force`. Restart the application afterwards. Migrations run on start if the backup is older.

## Retention

Audit events, query traces and check results older than `policy.audit.retention_days` (default 365) are deleted at every start.
An admin can also apply retention from Governance → Backup and retention.

## Local development

```sh
pip install -r backend/requirements.lock && pip install -e "backend[dev]"
semantic-forge serve                         # API + built UI on :8100
cd frontend && npm ci && npm run dev         # hot-reloading UI on :5173, proxied to :8100
pytest                                       # unit, integration, security (+ e2e if Playwright and Chrome exist)
```

After UI changes, run `npm run build` and commit `backend/semantic_forge/static`. CI checks that the committed build is up to date.
