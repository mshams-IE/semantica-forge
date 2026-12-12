# Configuration and environment variables

Precedence, highest first: **environment → `helios.toml` (`HELIOS_CONFIG`) → values saved in the UI → Helios defaults.**
A value set by the environment or the file shows in the UI as locked, with its source.

## Semantic Forge (`SF_*`, deployment-level, not editable in the UI)

| Variable | Default | Meaning |
|---|---|---|
| `SF_MODE` | `demo` | `enterprise` for production (fail closed) or `demo` for a trial. Set once; Live and Demo are workspaces switched in the app |
| `SF_DATA_DIR` | `$CDSW_PROJECT_DIR/semantic-forge-data` | all persistent state |
| `SF_DATABASE_URL` | SQLite in `SF_DATA_DIR` | application database (PostgreSQL optional) |
| `SF_SECRET_KEY` | generated per installation (demo) | encrypts secrets saved in the UI: a generated Fernet key, or any passphrase of 16+ characters (stretched with scrypt). Demo mode: blank or invalid → a key generated once for this installation (`semantic-forge-data/.sf-demo-secret.key`). Enterprise: required and validated before start |
| `SF_AUTH_MODE` | `workbench` on Workbench, else `local` | `workbench` (people sign in with their Workbench account via the application proxy), `local`, `proxy_header` or `jwt` |
| `SF_LOCAL_USER` | the AMP deployer, else `demo-admin` | the user in `local` mode |
| `SF_TRUSTED_USER_HEADER` | — | header carrying the user in `proxy_header` mode |
| `SF_TRUSTED_PROXY_SECRET` | — | shared secret the proxy must send in `X-SF-Proxy-Secret` |
| `SF_JWT_JWKS_URL`, `SF_JWT_ISSUER`, `SF_JWT_AUDIENCE`, `SF_JWT_USERNAME_CLAIM` | — / — / — / `preferred_username` | JWT verification |
| `SF_ADMIN_USERS` | the AMP deployer | comma-separated administrators; when blank, the person who deployed the AMP (recorded by the setup job from `PROJECT_OWNER` / `HADOOP_USER_NAME`, once) |
| `SF_HOST`, `SF_PORT` | `127.0.0.1`, `CDSW_APP_PORT` or 8100 | bind address |
| `SF_LOG_LEVEL` | `INFO` | JSON logs on stdout, secrets scrubbed |
| `SF_INSTALL_DEMO` | `true` | optional: `false` skips installing the refinery demo pack into the Demo workspace during setup |
| `SF_PIP_FIND_LINKS` | auto-detected | optional: a wheel folder or archive outside the project (a bundled `wheelhouse/` needs nothing) |
| `SF_FORCE_REINSTALL` | `false` | optional: reinstall dependencies even if unchanged |

The AMP form shows only three security-bootstrap variables (`SF_MODE`, `SF_SECRET_KEY`, `SF_ADMIN_USERS`); the other
sign-in variables above can be set as project environment variables when needed. They stay out of the browser on purpose: changing how people sign in, or the key that
encrypts secrets, must not be possible from inside the application. Everything else is configured in **Admin and settings**:

- Impala (caller identity defaults to `impersonate`);
- Atlas;
- the LLM endpoint;
- TLS trust;
- policies, documents, agent access and demo packs.

The other variables in this page remain available as optional overrides.

## Helios (read by Helios itself; shown locked in the UI)

| Variable | Maps to |
|---|---|
| `HELIOS_PROFILE=workbench` | enables the Workbench variables below (set automatically on Workbench) |
| `INFERENCE_BASE_URL`, `INFERENCE_MODEL`, `INFERENCE_TOKEN` / `INFERENCE_API_KEY` | `[llm]` (OpenAI-compatible provider) |
| `LLM_PROVIDER` | `llm.provider` |
| `IMPALA_HOST`, `IMPALA_PORT`, `IMPALA_DATABASE`, `IMPALA_HTTP_PATH` | `[connections.default]` (engine `impala`) |
| `IMPALA_PROXY_DELEGATION=true` | `identity = "impersonate"` (also the default when unset) |
| `WORKLOAD_USER`, `WORKLOAD_PASSWORD` | Impala service credentials |
| `ATLAS_BASE`, `ATLAS_USER`, `ATLAS_PASS`, `ATLAS_VERIFY_SSL` | `[catalogs.default]` (catalog `atlas`) |
| `HELIOS_DATA_DIR` | Helios data directory (the AMP sets it inside the project) |
| `HELIOS_REGISTRY_URL` | Helios registry database |
| `HELIOS_LLM__*`, `HELIOS_CONNECTIONS__<NAME>__*`, … | any Helios setting, nested with `__` |
| `HELIOS_CONFIG` | path of a `helios.toml` |

## UI-managed sections

LLM and AI inference · Impala · Apache Atlas · Registry and storage · TLS and trust ·
Discovery and governance policies. Every section except the policies has a **Test** button
that runs against the values in the form, saved or not. Changes marked **restart**
(registry URL, artifact location, CA bundle) apply after a controlled application
restart. Everything else applies to the next request or job.
