# Administration guide

## First launch

Open the application. If no warehouse or demo pack is configured, the overview links to
**Setup**. Choose one of two paths:

- **Connect my Cloudera environment:** AI inference endpoint → Impala → Atlas (optional). Each
  step has **Test connection**, which runs against the values in the form before you save them.
- **Explore with a demo pack:** installs the Refinery Intelligence pack (synthetic SAP PM
  and PI System data in DuckDB, with a curated reference model). An LLM is optional.

Values that come from the project environment appear locked, labelled with their source.
Change those in the project settings, not in the application.

## Admin and settings

- **Configuration:** one section per integration. Secrets are write-only: the field shows
  *set* and a fingerprint. Typing replaces the value and **Clear** removes it.
- **Roles:** grant `admin`, `modeler`, `reviewer` or `consumer`. Users named in
  `SF_ADMIN_USERS` are always administrators. Anyone signed in without a grant is a consumer.
- **Audit trail:** every configuration change (keys only, never values), test, role change,
  denial, demo installation and Helios tool call. Filter by action prefix, for example `config.`, `access.` or `helios.`.
- **Diagnostics:** versions (Semantic Forge, every Helios package, Ossie spec), mode,
  application database revision, Helios health and the last configuration error.

## Operations

- Health: `GET /api/health` (liveness), `GET /api/ready` (database, Helios, deployment checks; returns 503 when not ready).
- Logs: JSON lines on stdout, with secrets scrubbed. Each API request carries an `X-Request-ID`, which also appears in UI error messages.
- Restart safety: jobs that were running when the process stopped are marked `interrupted`.
- Re-run any AMP step from the Jobs page; every step is idempotent.
- Refresh demo data: the demo timestamps are anchored to the install date. Reinstall with
  `semantic-forge install-demo refinery --rebuild` to move them to today.
