# Security guide

## Assumptions

1. In enterprise mode, the application is reachable **only** through an authenticating proxy
   (Workbench application authentication with `bypass_authentication: false`, or the
   customer's gateway), or it verifies JWTs itself. The proxy is configured to remove any
   client-supplied copy of the user header. `SF_TRUSTED_PROXY_SECRET` protects against direct
   requests that would forge it.
2. The warehouse is the authority for data access. Semantic Forge never widens it. User queries
   run as the user (Impala `doAs` with an `EFFECTIVE_USER()` check, or the caller's token). Ranger
   policies apply as usual.
3. `SF_SECRET_KEY` is managed outside the application (a project secret or vault) and rotated by
   re-entering the UI-managed secrets after the change.

## Controls in this build

| Control | Implementation |
|---|---|
| Fail-closed start-up | `AppSettings.problems()`: enterprise mode refuses `local` auth, a missing secret key, missing admins, or incomplete proxy or JWT settings |
| Verified identity | `Authenticator`: proxy header with constant-time shared-secret check, or JWT (signature, `exp`, `iat`, issuer, audience) |
| Roles | admin, modeler, reviewer, consumer; denials are audited (`access.denied`) |
| Caller-identity queries | Helios `EngineIdentityAuthorizer`: `service` connections cannot run user queries; the demo exception covers only pack-registered DuckDB sources in demo mode |
| Secrets | Fernet-encrypted at rest; write-only in the API (only `set` and a short fingerprint are returned); environment secrets never displayed |
| Redaction | secret-named keys, URL credentials and known secret values are scrubbed from logs, audit details, job events and error messages |
| Input validation | Pydantic models; identifier allow-list for schema browsing; no user text is spliced into SQL (Helios compiles queries from model definitions) |
| Browser hardening | strict CSP (`default-src 'self'`, no inline scripts, no data: fonts), `nosniff`, `SAMEORIGIN`, `no-store` on the API |
| Supply chain | pinned `requirements.lock` and `package-lock.json`; `pip-audit` and `npm audit` in CI (0 known vulnerabilities at the time of the test report) |

| Prompt-injection containment | metadata is wrapped as untrusted data in prompts; LLM output must validate against approved names (Ask) or a schema (discovery); the LLM never writes SQL on the governed path |
| Query limits | row limit and timeout policies on every Ask and MCP query; read-only by construction (Helios compiles `SELECT` only) |

## Workspaces

- Live and Demo share sign-in, roles, settings and secrets, but no content: separate application databases, Helios
  registries, artifacts, documents indexes and agent tokens. Demo's Helios configuration contains only the demo packs'
  DuckDB connections; Live's never contains them. Tests check both directions (`tests/integration/test_workspaces.py`).
- Demo queries run under the demo authorizer (synthetic DuckDB, no warehouse identity) in both modes; Live keeps Helios's
  fail-closed rule for every connection.
- Access to Demo follows `policy.workspace.demo_access`. Inside Demo, people allowed in get modeler and reviewer rights
  over synthetic content; administrator rights are never granted by a workspace.
- The workspace cookie is `HttpOnly`, `SameSite=Strict`, and `Secure` over HTTPS. It only selects content; it grants nothing.
- An agent token works only in the workspace that created it, and a Demo token stops working when its owner loses Demo access.
- Every audit event records its workspace; administrators see one trail and can filter it.

## Agent (MCP) endpoint

`POST /mcp` speaks MCP JSON-RPC over Streamable HTTP (JSON responses). It is **not** the stdio `helios-mcp` server exposed to a network.

| Control | Implementation |
|---|---|
| Authentication on every request | an agent token (`Authorization: Bearer sfpat_…` or `X-SF-Token`) or, in JWT mode, a verified JWT. No anonymous access in any mode, demo included. |
| Identity | the token's owner or the JWT subject. Tool arguments cannot carry a user: unknown arguments are rejected. Roles are read at call time. |
| Token storage | `sfpat_<id>_<secret>`; only SHA-256(secret) is stored; the secret is shown once; constant-time comparison; expiry capped by `policy.mcp.token_max_days`; revocable by the owner or an admin |
| Scope | per-token tool and model allow-lists; `policy.mcp.allow_query` can limit agents to metadata; `policy.mcp.enabled` switches tokens off |
| Proxy consistency | in proxy-header mode, if the trusted proxy also asserts a user, it must be the token's owner |
| Abuse limits | per-token rate limit (`policy.mcp.rate_per_minute`, HTTP 429); row-limit cap on `run_query` |
| Browser protection | requests with a foreign `Origin` are refused (DNS-rebinding protection from the MCP transport specification) |
| Audit | `mcp.session`, `mcp.call.<tool>` (ok, error, denied with reason) and `mcp.auth` failures; Ask traces record channel `mcp` |

Warehouse identity for agent calls: with an agent token there is no end-user credential to pass through, so real
warehouse queries need Impala proxy delegation (`doAs`) for the token owner. Without delegation, Helios's
`EngineIdentityAuthorizer` refuses the query. It never falls back to the service identity. In JWT mode the agent's JWT is passed
through as the caller token.

## Ontology and documents

- LinkML imports are limited to `linkml:types` and `sf_core`. Any other import is refused before parsing, so a schema cannot make the
  parser fetch URLs or read local files.
- Document results are filtered by role ACL before anything is returned. The HTTP adapter sends the verified user to the search endpoint so it can
  enforce its own ACLs, uses an encrypted token, and drops non-http(s) links.
- Identifier verification reads identifier columns through Helios's data policy as the signed-in user (`DataPolicy.can_access`
  with the caller), never with a service identity. Values are cached per user for ten minutes.

## Governance checks

- Evaluations, drift scans and quality rules run SQL that Semantic Forge writes, through `services/governed_sql.py`.
  Every dataset is checked against the model's single authorized data source and Helios's data policy for the caller
  before the engine runs anything. There is no service-identity path.
- Baseline (LLM) SQL is parsed with sqlglot and must be one SELECT over tables of the model. Anything else is rejected before
  it runs.
- Backups contain encrypted secrets only. Restore verifies every file's SHA-256 and refuses unsafe paths.
