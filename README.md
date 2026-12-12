# Semantic Forge — AI Data Product Studio

**Transform enterprise data into business knowledge.** · Powered by Cloudera

Semantic Forge turns raw lakehouse tables into governed, machine-understandable business
knowledge. It uses [Helios](https://github.com/Christopheraburns/helios) for semantic
discovery, review, publication and deterministic SQL compilation. Models are stored in the portable
[Apache Ossie](https://github.com/apache/ossie) format. Approved semantics are served to people and AI
agents, and every query runs as the person asking.

It ships as a single Cloudera AMP: one application process, one port. Helios is embedded
as a Python library. There is no Helios server, graph database, vector database or GPU to deploy.

> **Status: all 7 planned phases are built.** The modules are: discovery and review, relationship explorer, data products with ODCS contracts,
> model registry, Ask enterprise data, authenticated MCP for agents, ontology studio, document intelligence, and governance and trust.
> One deployment serves two workspaces: **Live** (your estate) and **Demo** (synthetic packs), switched from the top bar with no
> restart and kept apart in storage, registry, documents and agent tokens. Recommended production setup:
> [docs/deployment.md](docs/deployment.md#recommended-production-setup-one-deployment-two-workspaces).
>
> 122 automated tests pass locally (the 115 non-browser tests also on Python 3.11, the Workbench runtime), and the offline install was verified with no network.
> Nothing has run against a real Cloudera cluster yet. See [the feature matrix](docs/feature-matrix.md) and the [test report](docs/test-report.md)
> for what is verified, what still needs a Cloudera environment (🧪) and what depends on upstream Helios (⬆️).

## What it does

| Module | What you get |
|---|---|
| Executive overview, connection map | Live state of sources, models, products, agents and checks, with animated topology |
| AI semantic discovery → review studio | Harvest and profile tables, verify joins on the data, LLM proposals with evidence, explicit approvals, publish to Ossie |
| Relationship explorer | Flow and constellation views of verified joins with match ratios and cardinality |
| Data product factory, model registry | Lifecycle with gates, ODCS v3.1 contracts, pinned revisions, content-addressed Ossie revisions, diffs and rollback |
| Ask enterprise data | Business questions answered only from approved semantics, run as you, with evidence and traces; refusals instead of guesses |
| Agents and MCP | Authenticated remote MCP (Streamable HTTP), scoped hashed tokens, tool catalog, tester and live monitoring |
| Ontology studio | Versioned LinkML parsed by Helios, mappings to datasets, AI-assisted class proposals |
| Document intelligence | Search with ACLs; identifiers in documents verified against the warehouse as you |
| Governance and trust | Grounded vs. text-to-SQL evaluations, schema drift, product quality rules, traces, approval trail, backup, retention |

**First time?** Open the app and click **Guided demo** in the top bar: a 3-minute quick tour, or a 12-minute presenter-ready story with talking points.

## Quick start (local, demo mode)

```sh
python -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.lock && pip install -e backend
semantic-forge install-demo refinery        # synthetic SAP PM + PI System data, curated model, ontology, documents
semantic-forge install-demo telecom         # optional second domain
semantic-forge serve                        # http://127.0.0.1:8100
```

## Deploy as a Cloudera AMP

1. In Cloudera AI Workbench, create a project from this Git repository (AMP). The
   `.project-metadata.yaml` runs one setup job (check the runtime, install pinned dependencies, initialize the
   database, Helios registry and demo pack) and then starts the application.
2. Open the **Semantic Forge** application. The setup wizard detects Workbench
   environment variables (`IMPALA_*`, `WORKLOAD_*`, `ATLAS_*`, `INFERENCE_*`) and lets an
   administrator configure and test the rest in the UI.
3. The AMP asks only for five security settings, which all default to demo mode. Everything else is configured in the application.
   For production, switch to enterprise mode: `SF_MODE=enterprise`, a verified `SF_AUTH_MODE`,
   `SF_SECRET_KEY` and `SF_ADMIN_USERS`. See the [deployment guide](docs/deployment.md).

**Air-gapped clusters:** `PYTHON=python3.11 offline/make_release.sh` builds one archive with the project and every package.
Import it as an AMP from an internal Git server, or upload it and run `python amp/setup_all.py`. No settings are needed, and the AMP verifies
the packages before installing. See [docs/airgapped.md](docs/airgapped.md).

Operations: `semantic-forge backup` writes a verified zip; `semantic-forge restore <zip> [--force]` restores it with the app stopped.

## Repository

```
.project-metadata.yaml   AMP specification (one setup job → application; 5 bootstrap variables)
amp/                     idempotent AMP task scripts and the application launcher
backend/semantic_forge/  FastAPI app, Helios adapter, config center, security, jobs, demo packs
backend/semantic_forge/static/   prebuilt UI (committed: Workbench runtimes have no Node.js)
frontend/                React + TypeScript source of the UI
offline/                 air-gap release builder (make_release.sh), wheelhouse build, manual offline install
tests/                   unit, integration, security and browser end-to-end tests
docs/                    architecture, deployment, admin, user, security, troubleshooting, test report
```

## Documentation

- [Architecture](docs/architecture.md)
- [Deployment](docs/deployment.md)
- [Air-gapped installation](docs/airgapped.md)
- [Configuration and environment variables](docs/configuration.md)
- [Administration guide](docs/admin-guide.md)
- [User guide](docs/user-guide.md)
- [Security guide](docs/security.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Feature matrix](docs/feature-matrix.md)
- [Test report](docs/test-report.md)

## License

Apache-2.0. Helios, Apache Ossie and the other dependencies keep their own licenses.
"Cloudera" is a trademark of Cloudera, Inc.; this project uses the name only to describe
the platform it runs on.
