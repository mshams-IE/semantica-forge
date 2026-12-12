# Test report — all phases (2026-12-12)

Environments:

- **Main run:** Linux with Python 3.13, Helios 0.3.0 from PyPI, DuckDB 2.0.1, Node 22 and headless Chrome. All 122 tests passed.
- **Workbench runtime check:** Python 3.11. All 115 non-browser tests also passed there (environment originally built from the offline wheelhouse).

No Cloudera cluster, Atlas or inference endpoint was available.

## Results

| Suite | File | Tests | Result |
|---|---|---|---|
| Unit: configuration precedence, secrets and passphrase keys, Workbench detection, validation | `tests/unit/test_config_service.py` | 12 | ✅ |
| Unit: AMP metadata, one setup job, bootstrap-only variables, kernel compatibility | `tests/unit/test_amp_metadata.py` | 4 | ✅ |
| Unit: air-gap package source detection and wheelhouse validation | `tests/unit/test_install_source.py` | 7 | ✅ |
| Unit: ODCS v3, every quality-rule kind yields a valid contract | `tests/unit/test_contracts.py` | 1 | ✅ |
| Foundation: demo install, Ossie publish, Helios compile and run, refusals, restart persistence, diagnostics, connection map, telecom | `test_demo_and_helios.py` | 11 | ✅ |
| Security: fail-closed start, proxy secret, roles and audited denials, no secrets in responses or logs, headers, input validation | `test_security.py` | 10 | ✅ |
| Security: Workbench sign-in, deployer as admin, no silent fallback outside demo mode | `test_workbench_auth.py` | 6 | ✅ |
| Discovery and review | `test_discovery_review.py` | 5 | ✅ |
| Registry and data products, including the seeded second revision | `test_registry_products.py` | 5 | ✅ |
| Ask enterprise data | `test_ask.py` | 9 | ✅ |
| Answer correctness: numeric ranking in SQL, ascending "lowest", exact top N, value and time-window filters, every suggestion chip, both reference suites, partial answers, answer → product, seeded demo content, one coverage definition, live MCP node | `test_answer_correctness.py` | 14 | ✅ |
| Authenticated MCP, including the official MCP SDK client | `test_mcp.py` | 10 | ✅ |
| Ontology studio and document intelligence | `test_knowledge.py` | 8 | ✅ |
| Governance: evaluations, drift, quality, traces, retention, backup and offline restore | `test_governance.py` | 8 | ✅ |
| Workspaces: Demo content never reaches Live (models, products, sources, documents, suites), access policy and presenter role, agent tokens stay in their workspace, reset and remove touch only Demo, upgrade moves demo packs out of Live | `test_workspaces.py` | 5 | ✅ |
| Browser end to end: demo flow, Ask, agent center, ontology and documents, governance, both guided tours, Live/Demo switch across tabs (no console errors) | `tests/e2e/test_ui.py` | 7 | ✅ |
| **Total** | | **122** | **✅ 122 passed** |

**About the LLM in these tests:** the propose step in `test_full_flow_propose_review_publish` uses
`tests/fixtures/recorded_llm.py`, a deterministic test double that answers from the evidence in
Helios's prompts. It proves the plumbing (prompts carry the injection guard and the modeler's
context; Helios accepts the output; review and publication work), not the quality of real AI
proposals. The application never uses it. Quality of proposals with a real endpoint is
**not yet tested** (needs Cloudera AI Inference or another OpenAI-compatible endpoint).

Other checks (final run): `ruff` clean · `tsc` strict clean · Vite build committed · `pip-audit` on `requirements.lock`: 0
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
- Offline install on a real air-gapped Workbench. The mechanism is verified here with no network on Python 3.11; see below.

Phase 2 adds evidence for criteria 4 (schemas retrieved: DuckDB here, Impala 🧪), 5 (relationships verified against data),
7 (edit, approve, reject) and 8 (publication through Helios's Publisher). Criterion 6 (a real LLM produces proposals) is
🧪: wiring is tested with the double. Criteria 9, 10, 13 and 19 are covered by the phase 3–7 sections below.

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

## Phase 7 — Governance and trust

`tests/integration/test_governance.py` (8 tests):

- **Evaluation:**
  - The refinery suite runs as the caller. Grounded answers are scored against the reference SQL's result, and R05 (cost by equipment type) matches exactly.
  - Without an LLM the baseline is marked *not run* and is never faked.
  - With a test double, a destructive baseline statement is rejected before it runs, and a plausible but wrong baseline is scored *different*.
- **Drift:** dropping a column is reported as breaking, and adding one as an addition.
- **Quality:**
  - Four contract rules run as the caller.
  - Valid values correctly fails, because criticality C exists.
- **Traces, approvals and coverage:** traces, the approval trail and coverage are present (refinery: 100% ontology-mapped).
- **Retention:** retention deletes old audit events.
- **Backup:**
  - The zip contains app.db, documents.db and the Helios files.
  - `semantic-forge restore` into an empty directory works.
  - A second restore without `--force` is refused.
  - `semantic-forge check` on the restored data reports the published model.
  - A tampered archive is refused on checksum.
- **Roles:** consumers cannot back up, prune, read traces or scan drift.

Evaluation result, deterministic planner (no LLM): **5 of 5** reference questions correct on both packs (it was 3 of 5
before the planner learned values and time windows). All 10 suggestion chips are answered with rows and checked by tests.
Questions outside the approved model are still refused. Accuracy with a real LLM planner is 🧪.

**Bug found and fixed while adding workspaces:** saving settings rebuilt only the current workspace's Helios runtime, so
the other workspace kept old LLM settings until a restart. Settings changes now rebuild every workspace (covered by
`test_connection_map_reports_state_without_secrets`).

**Upgrade verified on real data:** a data folder created by the previous release (both packs in Live, plus a product
packaged from an answer) was started with this release: both packs, every revision, the five products, traces, checks,
ontology version and documents moved to Demo; Live was left empty; the move ran once.

**Bug found and fixed while seeding the demo:** a `row_count_min` quality rule produced an invalid ODCS v3 contract
(`mustBeGreaterThanOrEqualTo` instead of `mustBeGreaterOrEqualTo`), which blocked publication of any product using it.

`tests/e2e/test_ui.py::test_governance_evaluation_drift_traces_and_backup` runs an evaluation, a drift scan, the traces, the approval trail,
the trust gauges and a backup download in the browser.

## Offline installation (verified)

1. `PYTHON=python3.11 offline/build_wheelhouse.sh` built 84 files, including `pure-sasl`, which is source-only and was built into a wheel.
2. In a Linux network namespace with no network (`unshare -rn`, loopback only; `curl https://pypi.org` failed):
   1. `offline/install_offline.sh` verified the checksums and installed everything into a fresh Python 3.11 venv with `--no-index`.
   2. `semantic-forge install-demo refinery` produced the same revision `1faf353a…`, the ontology and 45 documents.
   3. `semantic-forge serve` answered `/api/ready` with `ready`.
   4. A governed question was answered, and the UI was served with no external hosts.

Two defects were found and fixed:

- `requirements.lock` had been compiled on Python 3.13. It pinned `Deprecated==3.0.1`, which needs Python 3.12 or later, so the AMP install
  step would have failed on the Python 3.11 runtime. The lock is now compiled for Python 3.11.
- CLI JSON output was mixed with logs, because logs went to stdout. Logs now go to stderr.

## Air-gap release

`PYTHON=python3.11 offline/make_release.sh` produced:

- `semantic-forge-0.1.0-airgap.tar.gz` and `.zip` (62 MB each);
- `wheelhouse-0.1.0.zip`;
- the `.sha256` file.

The script refused to build from a dirty tree, and checked that the bundled wheelhouse covers every pinned package before writing the archive.

Then, inside a Linux network namespace with **no network** (`curl https://pypi.org` fails), with fresh Python 3.11 environments and **no
`SF_PIP_FIND_LINKS` or other settings**:

| Check | Result |
|---|---|
| Transfer checksums (`sha256sum -c *.sha256`) and every file in the release (`SHA256SUMS.release`) | ✅ |
| Path A, release as the project: step 0 found and verified `wheelhouse/`; steps 1 and 2 installed and initialized; `launch_app.py` answered `/api/ready` with `ready` | ✅ |
| Rerunning step 1 skips the install (`already installed … dependencies unchanged`) | ✅ |
| A corrupted wheel stopped in step 0: `duckdb-… does not match its checksum` | ✅ |
| A missing wheel stopped in step 0: `sqlglot==30.40.0 is not in the wheelhouse` | ✅ |
| A Python 3.12 runtime with the 3.11 wheelhouse stopped with `… is there but not for this runtime (Python 3.12, linux)` | ✅ |
| Path C, code without packages: step 0 reports `no package source`; after uploading `wheelhouse-0.1.0.zip` to the root, it is extracted and verified | ✅ |
| Path B, `python amp/setup_all.py`: runs steps 0 → 2, then (outside Workbench) prints the manual application settings | ✅ steps · 🧪 cmlapi creation |

One defect was found and fixed: the "unchanged dependencies" fingerprint included `backend/build/`, which pip creates, so reruns reinstalled.
The `air-gap release` GitHub workflow is written but has not run (🧪).

## Single setup job

After a Workbench run hit `DEADLINE_EXCEEDED` while the AMP waited for the first of three job starts, the AMP was changed to
one setup job, `amp/setup.py`, which runs the three steps in one session. Its project variables were cut to the five security-bootstrap ones:

- Impala identity now defaults to `impersonate` in the app.
- `HELIOS_PROFILE` is set automatically on Workbench.
- The demo pack installs only in demo mode.

Verified with no network on Python 3.11:

- `amp/setup.py` ran all three steps (wheelhouse found and verified, install, initialize with the demo pack), and the application answered `ready`.
- A rerun skipped the install and the demo pack, and took about 1 second.

Not verified (🧪): the AMP itself on Workbench after this change.
