# Test report — phases 1–6 (2026-12-11)

Environment: Linux, Python 3.13 (the AMP targets 3.11+), Helios 0.3.0 from PyPI, DuckDB 2.0.1,
Node 22, headless Chrome. No Cloudera cluster, Atlas or inference endpoint was available.

## Results

| Suite | Tests | Result |
|---|---|---|
| Unit (config precedence, secrets, Workbench detection, validation, AMP metadata) | 9 | ✅ 9 passed |
| Integration (demo install → Ossie publish, overview from live state, Helios compile and run, refusals, restart persistence, LLM diagnostics) | 9 | ✅ 9 passed |
| Security (fail-closed start-up, proxy secret, roles and audited denials, secret leakage in responses, audit and logs, headers, input validation, redaction) | 8 | ✅ 8 passed |
| Discovery and review (no-LLM run with real evidence, key scout finds SAP↔PI join, full propose → review → publish, explicit-approval rules, bulk accept, 409 on stale versions, edit history, large-table guard and resume, role checks, input validation) | 5 | ✅ 5 passed |
| Registry and products (document, validation, import, semantic diff, rollback with concurrency, invalid import refused; product lifecycle gates, ODCS validation, stale-edit 409, read-only after publish, new version and compare, catalog, materialization preview, role checks) | 5 | ✅ 5 passed |
| Connection map and telecom pack (no secrets in the map; governed KPIs show the storm region) | 2 | ✅ 2 passed |
| Browser end-to-end (demo install, discovery through the UI, graph, product creation with valid contract, registry, all built pages, no console errors, reduced motion, keyboard, theme) | 1 | ✅ 1 passed |
| **Total** | **39** | **✅ 39 passed** |

**About the LLM in these tests:** the propose step in `test_full_flow_propose_review_publish` uses
`tests/fixtures/recorded_llm.py`, a deterministic test double that answers from the evidence in
Helios's prompts. It proves the plumbing (prompts carry the injection guard and the modeler's
context; Helios accepts the output; review and publication work), not the quality of real AI
proposals. The application never uses it. Quality of proposals with a real endpoint is
**not yet tested** (needs Cloudera AI Inference or another OpenAI-compatible endpoint).

Other checks: `ruff` clean · `tsc` strict clean · `pip-audit` on `requirements.lock`: 0
known vulnerabilities · `npm audit --omit=dev`: 0 vulnerabilities · AMP flow simulated
locally (steps 0 → 1 → 2 → launch, then step 2 rerun): ready, and the same content-addressed revision was produced again.

## Acceptance criteria covered in phase 1

| # | Criterion | Evidence |
|---|---|---|
| 1 | Launches from its AMP configuration | Local simulation of all AMP scripts; `test_project_metadata_is_valid` · 🧪 Workbench run pending |
| 2 | Demo mode works without credentials | `test_demo_flow_and_pages`, `test_demo_install_publishes_a_valid_ossie_model` |
| 8 | Published models are valid Ossie | Curated model validated with Helios's `ossie.format.validate` before publishing |
| 11 | Helios compiles and executes supported queries | `test_governed_query_compiles_multi_hop_joins` (four-table join path) |
| 12 | Invalid metrics and unsupported relationships rejected | `test_unknown_metric_is_refused`, `test_cross_fact_request_is_refused_not_guessed` |
| 14 | Unauthorized access denied | `test_consumers_cannot_reach_admin_endpoints_and_denials_are_audited`, `test_proxy_header_requires_the_proxy_secret`, `test_service_identity_connection_is_refused_outside_demo` |
| 16 | Restart preserves state | `test_state_survives_restart` |
| 17 | Failed services give actionable diagnostics | `test_llm_test_diagnoses_unreachable_endpoint`, `test_llm_test_reports_missing_provider` |
| 18 | No credentials in browser responses or logs | `test_secrets_are_not_returned_or_logged`, `test_secrets_never_appear_in_view`, `test_secret_is_encrypted_at_rest` |
| 20 | No misleading hardcoded results | Overview reads only the registry, models and audit trail (`test_overview_is_computed_from_real_state`); unbuilt modules are labelled "planned" |

## Not run here: needs a Cloudera environment

These are written as runnable checks (the **Test connection** buttons and `semantic-forge check`)
but have **not** been executed against real services. Do not treat them as passed.

- 3 Real Impala connection and schema retrieval
- 15 Effective-user verification under Impala impersonation (`EFFECTIVE_USER()`)
- Atlas reachability and glossary listing
- Sample inference against Cloudera AI Inference or a Qwen endpoint
- AMP import on a real Workbench, including the application proxy's user header
- PostgreSQL registry and application database
- Offline install from a wheelhouse on an air-gapped runtime (`offline/` scripts are written but untested)

Phase 2 adds evidence for criteria 4 (schemas retrieved: DuckDB here, Impala 🧪), 5 (relationships verified against data),
7 (edit, approve, reject) and 8 (publication through Helios's Publisher). Criterion 6 (a real LLM produces proposals) is
🧪: wiring is tested with the double. Criteria 9, 10, 13 and 19 belong to later phases.

## Phase 4 — Ask enterprise data

`tests/integration/test_ask.py` (9 tests) and `tests/e2e/test_ui.py::test_ask_page_answers_with_evidence`:
keyword planner answers with evidence and an INNER JOIN trace; an off-domain question is refused with no SQL; scoping picks
telecom for “cell availability by region” and finds the COAST storm; a cross-fact plan (LLM test double) runs two governed
queries and combines them; invented metric names are refused; draft products cannot be asked; traces are private per user in
enterprise mode; all 9 reference questions from both packs are answered by the keyword planner without an LLM; the browser
renders the chart, SQL and refusal without console errors. Answering with a live LLM provider and Impala is 🧪 (not run here).

## Phase 5 — Authenticated MCP

`tests/integration/test_mcp.py` (10 tests):

- **Authentication:** unauthenticated, malformed and unknown tokens get 401; GET returns 405; a foreign Origin gets 403.
- **Token storage:** the secret is shown once and only its SHA-256 is stored.
- **Protocol:** initialize, `notifications/initialized` (202), tools/list and tools/call (Ask and run_query). Unknown tool and unknown method return JSON-RPC errors.
- **Identity:** the identity in the evidence is the token owner, and identity-like arguments are rejected.
- **Scope:** token tool and model scopes are enforced and denials are audited.
- **Revocation and policy:** revocation is immediate; the lifetime cap, the query-tool policy switch and the rate limit (429) all work.
- **Enterprise proxy mode:** a token works alone or with a matching proxied user, and a mismatched proxied user gets 401. Token isolation between users holds, and an admin can revoke.
- **SDK interop:** the official `mcp` Python SDK client (2.3.0) connects to a real server process and runs initialize, list_tools, list_models and ask_question.

`tests/e2e/test_ui.py::test_agent_center_token_tester_and_monitoring`: in the browser, create a token, see it in the
snippets, run the tester, open the catalog and monitoring, and revoke. No console errors.

🧪 Not run here: agents connecting through a real Workbench application proxy, and Impala delegation for token owners.

## Phase 6 — Ontology studio and document intelligence

`tests/integration/test_knowledge.py` (8 tests):

- **Ontology:**
  - The pack ontology parses with Helios's parser: kinds and layers are classified and the content hash is present.
  - The mapping validates cleanly, and reinstalling does not duplicate it.
  - Mapping problems are reported, and a remote import is refused.
  - New versions are bumped, diffed and published; the old version is retired.
  - The assistant's structural proposals are refined by an LLM test double. Its invalid names and parents are rejected, and the applied draft validates.
- **Documents:**
  - Document search verifies equipment numbers, tags, functional locations and maker + model numbers against the warehouse.
  - The decommissioned-equipment and nonexistent-tag traps come back as not found.
  - Role ACLs hide restricted documents from consumers, and consumers cannot upload.
  - Ask answers link documents that mention answer values.
  - The HTTP adapter sends the verified user and the bearer token, drops `javascript:` links, and never returns the token.

`tests/e2e/test_ui.py::test_ontology_studio_and_documents`: covers the ontology map, class selection, mappings, taxonomy, roadmap tab, document search with verified and unverified identifier chips, and the link graph. No console errors.

🧪 Not run here:

- a real enterprise search endpoint;
- identifier verification on Impala.
