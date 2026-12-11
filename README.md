# Semantic Forge — AI Data Product Studio

**Transform enterprise data into business knowledge.** · Powered by Cloudera

Semantic Forge turns raw lakehouse tables into governed, machine-understandable business
knowledge. It uses [Helios](https://github.com/Christopheraburns/helios) for semantic
discovery, review, publication and deterministic SQL compilation. Models are stored in the portable
[Apache Ossie](https://github.com/apache/ossie) format. Approved semantics are served to people and AI
agents, and every query runs as the person asking.

It ships as a single Cloudera AMP: one application process, one port. Helios is embedded
as a Python library. There is no Helios server, graph database, vector database or GPU to deploy.

> **Status: phase 6 of 7 (foundation; discovery, explorer and review; data products and model registry; Ask enterprise data; authenticated MCP for agents; ontology studio and document intelligence).** See [the feature matrix](docs/feature-matrix.md)
> for what is implemented, what is planned and what depends on upstream Helios.

## Quick start (local, demo mode)

```sh
python -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.lock && pip install -e backend
semantic-forge install-demo refinery        # synthetic SAP PM + PI System data, curated Ossie model
semantic-forge serve                        # http://127.0.0.1:8100
```

## Deploy as a Cloudera AMP

1. In Cloudera AI Workbench, create a project from this Git repository (AMP). The
   `.project-metadata.yaml` runs four steps in order: check the runtime, install pinned
   dependencies, initialize the database, Helios registry and demo pack, and start the application.
2. Open the **Semantic Forge** application. The setup wizard detects Workbench
   environment variables (`IMPALA_*`, `WORKLOAD_*`, `ATLAS_*`, `INFERENCE_*`) and lets an
   administrator configure and test the rest in the UI.
3. For production, switch to enterprise mode: `SF_MODE=enterprise`, a verified `SF_AUTH_MODE`,
   `SF_SECRET_KEY` and `SF_ADMIN_USERS`. See the [deployment guide](docs/deployment.md).

For air-gapped clusters, see [offline installation](docs/deployment.md#air-gapped-installation).

## Repository

```
.project-metadata.yaml   AMP specification (check → install → initialize → start)
amp/                     idempotent AMP task scripts and the application launcher
backend/semantic_forge/  FastAPI app, Helios adapter, config center, security, jobs, demo packs
backend/semantic_forge/static/   prebuilt UI (committed: Workbench runtimes have no Node.js)
frontend/                React + TypeScript source of the UI
offline/                 wheelhouse build and offline install scripts
tests/                   unit, integration, security and browser end-to-end tests
docs/                    architecture, deployment, admin, user, security, troubleshooting, test report
```

## Documentation

- [Architecture](docs/architecture.md)
- [Deployment and air-gapped installation](docs/deployment.md)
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
