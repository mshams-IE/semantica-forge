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
| Demo: telecom | Seeded sites, cells, hourly KPIs, alarms, outages, tickets; curated Ossie model (15 KPIs); reference questions | ✅ |
| 3 AI discovery | Harvest → profile → propose with Helios as background jobs; objective and domain as trusted LLM context | ✅ (propose with a test double) · 🧪 with a real LLM |
| | Resume from the last finished stage; cancel between stages; interrupted-job recovery | ✅ |
| | Uncontrolled-scan guard: tables above the row limit are held until excluded or explicitly allowed | ✅ |
| | Key scout: verifies keys and joins Helios's naming rules miss (SAP EQUNR/TPLNR/AUFNR, PI AF SAP_EQUNR), within a check budget | ✅ |
| | Prompt-injection guard and call budget around the LLM; bounded retries | ✅ |
| | Atlas glossary terms and Impala query history in harvest | 🧪 (Helios harvests them when the catalog or engine provides them) |
| 4 Relationship explorer | Graph of datasets and joins from runs or published models; evidence panel (overlap, orphans, cardinality, origin) | ✅ |
| | Search, evidence filter, suggested/rejected toggle, neighbourhood focus, minimap | ✅ |
| | Lasso or Shift-select tables → new discovery scoped to them | ✅ |
| | Select tables in a published model → new data product | ✅ |
| | Business and ontology relationship layers | ✅ ontology relationships map semantic-model joins (Ontology studio → Mappings) |
| 5 Review studio | Evidence, rationale, risks, explicit-approval rules, alternatives, history with reviewer and time | ✅ |
| | Accept, reject, edit, clear, notes, bulk-accept low-risk above a threshold | ✅ |
| | Regenerate a dataset with the reviewer's business context | ✅ (test double) · 🧪 real LLM |
| | Optimistic concurrency (409 on stale versions); separation-of-duties policy | ✅ |
| | Publish through Helios's Publisher (validated Ossie, new revision) | ✅ |
| | Compare semantic revisions | ✅ in the model registry |
| 7 Data product factory | Owner, steward, domain, datasets, metrics, business rules, quality expectations, freshness/retention, access roles, consumers | ✅ |
| | Lifecycle draft → discovery → review → approved → published → active → deprecated, with readiness gates, reviewer role and separation of duties | ✅ |
| | ODCS v3.1.0 contract (YAML/JSON) generated from the product and the Ossie revision, validated against the vendored ODCS schema | ✅ |
| | Publishing pins the model revision and freezes the contract; new versions, clone, version compare (spec + contract diff), export | ✅ |
| | Marketplace-style catalog of published products with search | ✅ |
| | Optional materialization: generated CREATE VIEW proposal (not executed — a governed platform change) | ✅ preview · execution intentionally out of scope |
| 8 Model registry | Models with linked products; revision timeline; YAML/JSON inspection with highlighting; validation with warnings | ✅ |
| | Semantic diff between revisions (datasets, fields, joins, metrics) | ✅ |
| | Rollback/reactivation through Helios's activation log (optimistic concurrency, recorded) | ✅ |
| | Import (validated by Helios before writing) and export | ✅ |
| 9 Ask enterprise data | Grounded question → Helios compile → run as user → explain, with definitions, sources, join path, revision, identity and a stored trace | ✅ demo engine · 🧪 Impala (runs through the same Helios run_query path) |
| | Deterministic planner without an LLM: values and time windows read from the model and the data, ranking in SQL before the limit, business labels | ✅ (5/5 reference questions on both packs) |
| | "Partly answered" status and banner listing what was not applied | ✅ |
| | Answer → draft data product in one click, with quality rules and limitations | ✅ |
| | Keyword planner (no LLM) and LLM planner validated against approved semantics; invented names are refused | ✅ (LLM planner with a recorded test double) |
| | Refusal instead of guessed SQL; product scope pins the product's revision and metrics | ✅ |
| | Cross-fact questions | ✅ explicit multi-query plan, one governed query per fact, combined on shared dimensions and shown as such · ⬆️ single-query cross-fact needs upstream Helios |
| 11 Agents & MCP | Authenticated remote MCP (Streamable HTTP) over the 7 Helios tools plus `list_data_products`, `describe_data_product`, `ask_question` | ✅ verified with the official MCP Python SDK client |
| | Agent tokens: hashed, one-time display, expiry policy, tool and model scopes, revocation, rate limit | ✅ |
| | Agent integration center: connect snippets (Claude Code, Cursor/VS Code, Python SDK, HTTP), tool catalog, tester, live monitoring | ✅ |
| | Remote agents reaching the app through the Workbench application proxy | 🧪 depends on how your Workbench authenticates programmatic application access |
| | `show_trace`, `list_traces` | ⬆️ on Helios `main`, not in 0.3.0 |
| 6 Ontology studio | Versioned LinkML extensions on a shipped core, parsed by Helios's own ontology parser; content-hashed graph | ✅ |
| | Helios source mappings (class ↔ dataset, identifiers, relationships, glossary concepts), validated with Helios `mapping_problems` | ✅ |
| | Ontology map, taxonomy tree, mapping flow, version diff, reviewer publish with separation of duties, import with safe imports only | ✅ |
| | AI assistant: structural proposals for unmapped datasets and joins, optional LLM naming (validated), accepted into a draft | ✅ (LLM path with a test double) |
| | Instance knowledge graph (Helios graph gateway) | ⬆️ not in Helios 0.3.0 — shown as roadmap, nothing simulated |
| 10 Document intelligence | Built-in SQLite FTS5 index (demo corpus and uploads) or an enterprise search endpoint (HTTP) | ✅ built-in · 🧪 HTTP adapter tested against a mock endpoint only |
| | Role-based document ACL; restricted results are left out | ✅ |
| | Identifier matching (equipment numbers, tags, functional locations, manufacturer + model) verified against the warehouse as the caller through the ontology mapping | ✅ demo engine |
| | Related documents in Ask answers; `search_documents` MCP tool | ✅ |
| 12 Governance & trust | Evaluations: grounded answers vs. reference SQL, and baseline LLM text-to-SQL on raw tables (read-only check with sqlglot), stored per revision | ✅ grounded · ✅ baseline with a test double · 🧪 with a real LLM |
| | Schema drift: model fields vs. live table columns, as the caller | ✅ demo engine · 🧪 Impala |
| | Data quality: product contract rules (not null, unique, row count, valid values) run as the caller | ✅ |
| | Query traces, approval trail with CSV export, semantic coverage, trust gauges | ✅ |
| | Backup (verified zip) and offline restore CLI; retention of audit, traces and checks | ✅ SQLite · PostgreSQL app DB needs `pg_dump` |
| | Air-gap release: one archive (project, UI, Python 3.11 wheelhouse, manifest, checksums), auto-detected and pre-verified by the AMP, no settings | ✅ all AMP steps verified with no network on Python 3.11 · 🧪 real air-gapped Workbench, internal Git import |
| | Upload path: `amp/setup_all.py` runs the AMP steps and creates the application through cmlapi | ✅ steps · 🧪 cmlapi call (manual fallback printed) |

## Workspaces

| Capability | Status |
|---|---|
| Live and Demo workspaces in one deployment, switched from the top bar with no restart | ✅ |
| Separate registry, artifacts, products, traces, checks, ontology, documents, jobs and agent tokens per workspace | ✅ |
| Demo access policy (presenters, everyone, off) and the Demo presenter role | ✅ |
| One audit trail; every event records its workspace | ✅ |
| Reset and remove Demo; Live untouched | ✅ |
| Upgrade moves demo packs (and work built on them) out of Live, once | ✅ (local artifact storage) · 🧪 object-store artifacts: reinstalled in Demo, old copy left in place |
| Demo workspace content database on PostgreSQL | ❌ Demo always uses SQLite in the data folder, even when Live uses PostgreSQL |

