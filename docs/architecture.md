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
- **MCP:** `helios-mcp` is local, single-user and stdio-only. Semantic Forge will host an
  authenticated streamable-HTTP MCP endpoint over Helios's tool registry (phase 5).
