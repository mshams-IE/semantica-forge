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

## Workspaces (Live and Demo)

- **Who can open Demo:** Admin and settings → Governance policies → *Who can open the Demo workspace*
  (`presenters`, `everyone`, `off`). Grant the **Demo presenter** role under Roles.
- **Reset or remove Demo:** switch to Demo, then Data sources → Demo packs → *Demo housekeeping*. Reset deletes Demo's content
  and reinstalls the packs as a job; Remove leaves Demo empty. Both also delete agent tokens created in Demo. Live is never touched.
- **Audit:** Admin → Audit shows both workspaces; the API takes `?workspace=live|demo`.
- **Files:** Demo keeps its database, registry, artifacts and documents index in `semantic-forge-data/workspaces/demo/`,
  and backups include it. The synthetic warehouses are in `semantic-forge-data/demo/` and are rebuilt by Reset.
- `semantic-forge check` reports both workspaces; `semantic-forge install-demo` installs into Demo.

## Branding

The palette is aligned to the Cloudera look: signature orange on deep navy, with white and
neutral grays. All brand values live in one file, `frontend/src/styles/brand.css`. They are close
approximations, so replace them with the official values from your Cloudera brand portal. To show
the official Cloudera wordmark in the top bar, add it as `frontend/public/brand/cloudera-wordmark.svg`.
Until that file exists, the name is set in type. After either change, rebuild the UI (`npm run build`)
and commit `backend/semantic_forge/static`.

Motion: the data mesh background, the flowing architecture, the connection map and the animated
relationships all stop when the operating system asks for reduced motion.

## Agent access policy

Under **Admin → Governance**:

- `policy.mcp.enabled` switches agent tokens off. JWT callers in JWT mode and the in-app tester are unaffected.
- `policy.mcp.allow_query` limits agents to metadata tools.
- `policy.mcp.token_max_days` caps token lifetime.
- `policy.mcp.rate_per_minute` limits calls per token.

Admins can list everyone's tokens (`GET /api/agents/tokens?everyone=true`) and revoke any of them from the Tokens tab.

## Document intelligence

Under **Admin → Document intelligence**, choose `builtin` (local full-text index; installing the Refinery demo pack fills it and turns it on) or
`http` (your enterprise search endpoint: `POST {query, user, limit}` → `{results: [{id, title, snippet, url, acl}]}`, bearer token stored
encrypted). Modelers can add text documents to the built-in index with `POST /api/documents` (id, title, body, acl roles).
Identifier verification uses the **published** ontology mappings. Publish one first, or turn verification off.

## Who is administrator

When `SF_ADMIN_USERS` is blank, the person who deployed the AMP is the administrator. The setup job runs as that person and
records the Workbench project owner (`PROJECT_OWNER`) and their workload user (`HADOOP_USER_NAME`) once, in
`semantic-forge-data/.deployer.json`. Rerunning the job, even as someone else, does not change it. Everyone else who opens
the app signs in with their own Workbench account as a consumer, until an administrator grants them more under Admin → Roles.
Set `SF_ADMIN_USERS` to replace the deployer with a named list.

In demo mode, if the Workbench proxy sends no `Remote-User` header, the app acts as the deployer (logged once). Enterprise
mode never does this: without the header the request is refused.
