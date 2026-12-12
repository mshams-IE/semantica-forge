# Architecture

## Layers

| Layer | Component | Role |
|---|---|---|
| Physical | Apache Iceberg (system of record), Impala (SQL), Atlas (metadata, glossary, lineage), Ranger (authorization) | Data stays where it is. Nothing is copied into Semantic Forge. |
| Semantic | Helios 0.3.0 (embedded library), Apache Ossie `0.2.0.dev0` (the version Helios 0.3.0 writes), LinkML (ontology parsing) | Discovery, review, publication and deterministic SQL compilation. |
| Inference | Any OpenAI-compatible endpoint, including Cloudera AI Inference and locally hosted Qwen models | Proposes semantics. Not needed to query published models. |
| Application | Semantic Forge: FastAPI + React, one process and one port | Workflow, configuration, roles, audit, jobs, products, MCP hosting. |
| State | SQLite by default (PostgreSQL optional), with Helios's registry and artifact store alongside | Application metadata plus Helios's own stores. Neither copies the other. |

## Process model

```
Workbench application (CDSW_APP_PORT)
└── uvicorn → FastAPI
    ├── /api/*            JSON API (auth → roles → handlers)
    ├── /assets, /*       prebuilt React UI (same origin; strict CSP; no CDNs)
    ├── JobRunner         bounded thread pool; jobs persisted; interrupted jobs recovered
    └── HeliosRuntime     effective Settings → helios_serve.Stores (registry, models, engines,
                          catalog, data policy, audit sink); rebuilt safely on config change
```

## Configuration (one authority)

`ConfigService` builds a real `helios_cortex.settings.Settings`, or the Workbench profile
subclass, from these sources, highest precedence first:

1. environment (`HELIOS_*`, conventional names, Workbench variables when `HELIOS_PROFILE=workbench`),
2. a `helios.toml` named by `HELIOS_CONFIG`,
3. values saved in the UI (non-secret values in the app DB, secrets encrypted with `SF_SECRET_KEY`),
4. Helios defaults.

Values from 1 or 2 are shown locked in the UI. Every save is first dry-run through
Helios's own validation and the Cloudera plugins' option checks, so a bad value never
reaches the running application. After a save, the Helios runtime is rebuilt. If the
rebuild fails, the previous working runtime is kept.

## Identity and authorization

- **Who:** `local` (demo only), `proxy_header` (trusted proxy plus optional shared secret) or
  `jwt` (verified against the identity provider's JWKS). The username never comes from a request body or an agent.
- **What they can do in the app:** roles `admin`, `modeler`, `reviewer`, `consumer`.
- **What data they can see:** the warehouse decides. Helios's `EngineIdentityAuthorizer` allows
  a user query only when the connection runs it *as the caller* (`impersonate` or `token`).
  A `service` connection is refused. The single exception is the synthetic DuckDB demo
  packs: in demo mode only, `DemoDataAuthorizer` allows them, and only for data sources a demo pack registered.

## Workspaces

One process serves two workspaces. `Services.build` creates the Live view and a Demo view
(`services/container.py`); both share identity, roles, settings, secrets and the audit trail, and each has its own
content database, Helios runtime (registry and artifacts under its own `data_dir`), job runner and documents index.
`ConfigService.build(workspace=...)` gives Demo only the demo packs' DuckDB connections and Live everything except them.
A request picks its view after authentication (`api/deps.py`): the `X-SF-Workspace` header or the `sf_workspace`
cookie, checked against the access policy; asking for a workspace you cannot open answers from Live and says so in
`X-SF-Workspace-Denied`. Every API response names its workspace in `X-SF-Workspace`, and the UI refreshes if another tab
switched. MCP calls are routed by the workspace that holds the token.

## Ownership of state

| Owned by Helios | Owned by Semantic Forge |
|---|---|
| Data sources, models, semantic revisions (registry) | Configuration it manages, encrypted secrets |
| Published Ossie artifacts and discovery runs | Role assignments, audit trail |
| Compiler, search, tools, traces | Jobs and job events; later phases: data products, contracts, reviews, ontology extension, MCP tokens |

## Planned modules and upstream gaps

- **Compiler:** one fact table per request in Helios 0.3.0. Cross-fact questions will be handled as
  explicit, visible multi-query plans or curated views (phase 4), never as SQL guessed in a hidden step.
- **Trace tools:** `show_trace` and `list_traces` are on Helios `main` (commit T.9), not in 0.3.0. They will be adopted
  when Helios releases them.
- **Operational ontology:** Helios has a design but no code yet (sprints S0–S8 open).
  Semantic Forge will ship a clearly labelled LinkML extension (phase 6).
- **MCP:** `helios-mcp` is local, single-user and stdio-only, so it is not exposed. Semantic Forge hosts an
  authenticated Streamable-HTTP MCP endpoint (`/mcp`) over the same Helios tool registry plus governed
  data-product and Ask tools. Agents and the in-app tester share one dispatcher (`services/mcp_server.py`).

## Discovery and review (phase 2)

```
Discovery job (resumable)                                   Helios run store (per run)
  harvest  ── helios_model.Catalog.harvest ───────────────▶ harvest.json
  guard    ── row-count policy: hold large tables
  profile  ── helios_model.Profiler.profile ──────────────▶ profile.json
  scout    ── Semantic Forge key scout (TableProfiler.measure_overlap) ─▶ profile.json (+ "scout": true)
  propose  ── helios_model.Proposer + GuardedLLM ─────────▶ propose.json
Review     ── Proposals.accept/reject/edit/clear + save_review ─▶ review.json
Publish    ── helios_model.Publisher.publish ─────────────▶ Ossie artifact + registry revision
```

- **Key scout.** Helios 0.3.0 shortlists keys by name suffix (`_sk`, `_id`, `_key`). The scout adds
  data-verified primary keys, but only for tables Helios found none for, and only one per table.
  It also adds joins backed by name evidence (the same name, or one name containing the other)
  and by measured value overlap ≥ 95%, using Helios's own overlap query. Data-only candidates go to
  Helios's `suggested_relationships`, which the LLM judges. The number of checks is limited by policy.
- **GuardedLLM** wraps Helios's client. It labels warehouse metadata as untrusted data, keeps the
  modeler's objective in a separate trusted block, enforces a call budget and retries transient
  errors with backoff. The LLM never writes SQL on the governed path: Helios compiles queries from approved definitions.
- **Review.** Helios keeps the latest decision for each element. Semantic Forge adds a decision history,
  a review version (stale writes get 409), risk rules (business metrics, ambiguous or orphan-key joins,
  sensitive-looking fields, unknown column references and low confidence all need an explicit decision)
  and separation of duties.
