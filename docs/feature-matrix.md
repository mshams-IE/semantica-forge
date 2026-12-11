# Feature matrix

Legend: ✅ implemented and tested here · 🧪 implemented, needs a Cloudera cluster to verify ·
🗓️ planned (phase) · ⬆️ depends on upstream Helios

| Module | Capability | Status |
|---|---|---|
| Foundation | Single-process FastAPI + React app, one port, served UI, no CDNs | ✅ |
| | AMP packaging: check → install → initialize → start; idempotent reruns | ✅ simulated locally · 🧪 on Workbench |
| | Demo mode and fail-closed enterprise mode | ✅ |
| | App database with Alembic migrations (SQLite; PostgreSQL via URL) | ✅ SQLite · 🧪 PostgreSQL |
| | Persistent jobs with recovery of interrupted jobs | ✅ |
| | JSON logs with secret scrubbing; request ids; health and readiness | ✅ |
| 13 Admin & settings | Config center for LLM, Impala, Atlas, registry and storage, TLS, policies | ✅ |
| | Precedence env → helios.toml → UI → defaults; env values locked | ✅ |
| | Workbench variable detection (`HELIOS_PROFILE=workbench`) | ✅ |
| | Encrypted, write-only secrets | ✅ |
| | Dry-run validation through Helios and Cloudera plugin option checks | ✅ |
| | LLM test: endpoint, model list, sample inference, diagnostics | ✅ diagnostics · 🧪 real endpoint |
| | Impala test: connect, databases, effective-user verification | 🧪 |
| | Atlas test: reachability, glossaries | 🧪 |
| | Roles, audit trail, diagnostics | ✅ |
| | First-launch setup wizard | ✅ |
| 1 Executive overview | Live KPIs, semantic coverage, architecture flow, models, exceptions, activity | ✅ |
| 2 Data sources | Connections, Helios data sources, schema browser, demo packs | ✅ DuckDB · 🧪 Impala |
| 7 Demo: refinery | Seeded SAP PM, PI AF, PI archive, thresholds, document metadata; curated Ossie model; reference questions | ✅ |
| Demo: telecom | Network intelligence pack | 🗓️ phase 3 |
| 3 AI discovery | Harvest → profile → propose jobs, limits, cancel, resume | 🗓️ phase 2 |
| 4 Relationship explorer | Interactive graph, lasso to product | 🗓️ phase 2 |
| 5 Review studio | Evidence, rationale, risk, edit, regenerate, bulk accept, publish | 🗓️ phase 2 |
| 7 Data product factory | ODCS v3 contracts, lifecycle, catalog | 🗓️ phase 3 |
| 8 Model registry | Ossie inspection, validation, diff, rollback, import and export | 🗓️ phase 3 |
| 9 Ask enterprise data | Grounded question → Helios compile → run as user → explain | 🗓️ phase 4 (Helios compiler already verified in tests) |
| | Cross-fact questions | ⬆️ one fact per request in Helios 0.3.0 → explicit multi-query plans in phase 4 |
| 11 Agents & MCP | Authenticated remote MCP over Helios tools | 🗓️ phase 5 |
| | `show_trace`, `list_traces` | ⬆️ on Helios `main`, not in 0.3.0 |
| 6 Ontology studio | LinkML extension with roadmap labels | 🗓️ phase 6 · ⬆️ operational ontology not yet in Helios |
| 10 Document intelligence | Search adapter, identifier-based matching | 🗓️ phase 6 (optional) |
| 12 Governance & trust | Validation, drift, eval comparison, retention, backup | 🗓️ phase 7 |
