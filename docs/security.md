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

## Controls in this build (phase 1)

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

## Planned controls (later phases)

- Prompt-injection containment (phase 2): metadata and documents are wrapped as untrusted data in prompts, LLM output must validate against a schema, and the LLM never writes SQL on the governed path.
- MCP (phase 5): per-user or per-agent tokens issued by the application, mapped to a verified user; the user is never claimed by the agent.
- Query limits (phase 4): the row-limit and timeout policies are enforced on every governed query; read-only by construction (Helios compiles `SELECT` only).
- Retention (phase 7): audit retention policy enforcement and backup or restore of artifacts.
