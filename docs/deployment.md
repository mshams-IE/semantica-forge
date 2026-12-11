# Deployment

## Cloudera AMP (Workbench)

Requirements: a Python 3.11+ runtime (JupyterLab Standard), 2 vCPU / 8 GiB for the
application, about 2 GB of project disk. No GPU is needed: inference is a remote endpoint.

The AMP runs these steps in order. Each one is idempotent and can be rerun from the Jobs page.

| Step | Script | What it does |
|---|---|---|
| 0 | `amp/0_check_runtime.py` | Python version, disk space, prebuilt UI present, wheelhouse path valid |
| 1 | `amp/1_install_dependencies.py` | `pip install -r backend/requirements.lock` (index, `PIP_INDEX_URL` mirror or `SF_PIP_FIND_LINKS` wheelhouse), then the app |
| 2 | `amp/2_initialize.py` | app database migrations, Helios registry and artifact directories, demo pack (`SF_INSTALL_DEMO`), Helios health |
| app | `amp/launch_app.py` | applies the enterprise CA bundle, then serves on `CDSW_APP_PORT` (bound to 127.0.0.1) |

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
4. Impala with `IMPALA_PROXY_DELEGATION=true` (or Caller identity `impersonate` in the UI).
   The workload user needs Impala delegation (proxy user) rights. Use the **Impala → Test
   connection** button: it verifies `EFFECTIVE_USER()` matches the signed-in user.
5. `SF_MODE=enterprise`, then restart the application.

### Switching to PostgreSQL

Set `SF_DATABASE_URL` for the application database and `registry_url` (UI or
`HELIOS_REGISTRY_URL`) for Helios's registry. Run Helios's `registry upgrade` once. Use
shared object storage for artifacts (`artifact_storage.location`). A local directory is
for single-instance deployments only.

## Air-gapped installation

On a Linux x86_64 machine with internet access and **Python 3.11** (the Workbench runtime):

```sh
PYTHON=python3.11 offline/build_wheelhouse.sh wheelhouse
```

The script uses `pip wheel`, so the few source-only dependencies (for example `pure-sasl`) are built into wheels. It then writes `SHA256SUMS`.
Copy `wheelhouse/` into the project, set `SF_PIP_FIND_LINKS=/home/cdsw/wheelhouse`, and run the AMP. Step 1 then installs
with `--no-index`. The UI is prebuilt and its fonts are bundled. Nothing is downloaded at start-up. Configure an internal
inference endpoint, and add your enterprise CA bundle under **TLS and trust**. To verify the checksums and install by hand, run
`offline/install_offline.sh wheelhouse`.

Verified here: a wheelhouse built on Python 3.11 was installed into a fresh Python 3.11 environment inside a network namespace
with no network. The demo was installed, the server started, `/api/ready` was ready, a governed question was answered, and the
UI was served with no external hosts. This has not been run on a real air-gapped Workbench yet.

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
