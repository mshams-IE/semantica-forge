"""Install demo packs: build the synthetic DuckDB warehouse, register it with Helios as a
data source on its own connection, and publish the curated reference model through
Helios's artifact store and registry (the same path Helios's own sample uses)."""
from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Pack:
    id: str                      # also the Helios model id
    title: str
    industry: str
    description: str
    build: Callable[[Path], dict[str, int]]
    model: Callable[[], dict]
    suite: Callable[[], dict]

    @property
    def connection(self) -> str:
        return f"demo_{self.id}"


def _refinery() -> Pack:
    from semantic_forge.demo.refinery import generate, model
    return Pack("refinery", "Refinery Intelligence", "Oil and gas",
                "SAP PM equipment and maintenance orders with PI System sensor readings and approved engineering limits.",
                generate.build, model.model_document, model.reference_suite)


def _telecom() -> Pack:
    from semantic_forge.demo.telecom import generate, model
    return Pack("telecom", "Network Intelligence", "Telecommunications",
                "Radio sites and cells, hourly performance counters, alarms, outages and trouble tickets.",
                generate.build, model.model_document, model.reference_suite)


PACKS: dict[str, Callable[[], Pack]] = {"refinery": _refinery, "telecom": _telecom}
INSTALLED_KEY = "app.demo_packs"


def available() -> list[dict]:
    out = []
    for factory in PACKS.values():
        p = factory()
        out.append({"id": p.id, "title": p.title, "industry": p.industry, "description": p.description})
    return out


def warehouse_path(demo_dir: Path, pack_id: str) -> Path:
    return demo_dir / f"{pack_id}_warehouse.duckdb"


def connection_options(demo_dir: Path, pack_id: str) -> dict:
    return {"engine": "duckdb", "path": str(warehouse_path(demo_dir, pack_id).resolve()), "identity": "service"}


def install(pack_id: str, *, demo_dir: Path, runtime, config, actor: str, rebuild: bool = False) -> dict:
    from helios_cortex.artifacts import ArtifactStore
    from helios_cortex.domain import DataSource, DataSourceReference, Model
    from helios_cortex.ossie import dump_yaml
    from helios_cortex.ossie.format import validate
    from helios_cortex.registry import SemanticRevision

    if pack_id not in PACKS:
        raise KeyError(f"unknown demo pack {pack_id!r}")
    pack = PACKS[pack_id]()
    path = warehouse_path(demo_dir, pack.id)
    counts: dict[str, int] = {}
    if rebuild or not path.exists():
        counts = pack.build(path)
        log.info("built demo warehouse %s: %s", path, counts)
    config.register_connection(pack.connection, connection_options(demo_dir, pack.id))
    runtime.demo_connections.add(pack.connection)
    runtime.reload()
    settings = runtime.settings
    registry = runtime.registry()

    document = pack.model()
    errors = validate(document)
    if errors:
        raise ValueError(f"curated model for {pack.id} is not valid Ossie: {errors[:5]}")
    registry.save_data_source(DataSource(pack.connection, f"{pack.title} (demo)", "duckdb", pack.connection,
                                         description=f"Synthetic demo data: {pack.description}"))
    registry.save_model(Model(pack.id, f"{pack.title} (demo)", (DataSourceReference(pack.connection),),
                              description=document["description"]), status="published")
    published_at = datetime.now(UTC)
    manifest = {"model_id": pack.id, "run_id": None, "published_at": published_at.isoformat(), "published_by": actor,
                "datasets": len(document["datasets"]), "relationships": len(document["relationships"]),
                "metrics": len(document["metrics"]), "source": f"semantic-forge demo pack {pack.id} (curated)"}
    ArtifactStore.from_settings(settings).write_published_ossie(pack.id, document, dump_yaml(document), manifest)
    registry.save_semantic_revision(SemanticRevision(
        id=manifest["revision_id"], model_id=pack.id, sha256=manifest["sha256"], artifact_path=manifest["path"],
        published_at=published_at, size_bytes=manifest["size_bytes"], ossie_version=manifest.get("ossie_version")))
    suite_path = demo_dir / f"{pack.id}-suite.json"
    suite_path.write_text(json.dumps(pack.suite(), indent=1) + "\n")

    installed = set(config.ui_values().get(INSTALLED_KEY) or [])
    installed.add(pack.id)
    _store_installed(config, sorted(installed), actor)
    runtime.reload()
    return {"pack": pack.id, "connection": pack.connection, "model": pack.id,
            "revision": str(manifest["revision_id"]), "tables": counts, "suite": str(suite_path)}


def _store_installed(config, ids: list[str], actor: str) -> None:
    from semantic_forge.db import ConfigEntry, utcnow
    with config.db.session() as s:
        row = s.get(ConfigEntry, INSTALLED_KEY)
        if row is None:
            s.add(ConfigEntry(key=INSTALLED_KEY, value=ids, updated_by=actor, updated_at=utcnow()))
        else:
            row.value, row.updated_by, row.updated_at = ids, actor, utcnow()


def restore(*, demo_dir: Path, runtime, config) -> list[str]:
    """At startup: re-register the connections of packs installed earlier."""
    restored = []
    for pack_id in config.ui_values().get(INSTALLED_KEY) or []:
        if pack_id in PACKS and warehouse_path(demo_dir, pack_id).exists():
            pack = PACKS[pack_id]()
            config.register_connection(pack.connection, connection_options(demo_dir, pack_id))
            runtime.demo_connections.add(pack.connection)
            restored.append(pack_id)
    return restored


def install_extras(svc, pack_id: str, actor: str) -> dict:  # noqa: ANN001
    """Ontology and documents that ship with a pack. Idempotent; never overrides an admin's choice."""
    from semantic_forge.db import ConfigEntry, utcnow
    from semantic_forge.services.documents import DocumentService
    from semantic_forge.services.ontology import OntologyService
    out: dict = {}
    if pack_id == "refinery":
        from semantic_forge.demo.refinery import documents, ontology
        out["ontology_version"] = OntologyService(svc).seed(actor, "refinery", ontology.EXTENSION, ontology.MAPPING)
        out["documents"] = DocumentService(svc).index().upsert(documents.build(warehouse_path(svc.app.demo_dir, pack_id)))
        with svc.shared_db.session() as s:               # a setting: shared by every workspace
            if s.get(ConfigEntry, "app.documents.adapter") is None:
                s.add(ConfigEntry(key="app.documents.adapter", value="builtin", updated_by=actor, updated_at=utcnow()))
    return out


def install_all(svc, pack_id: str, actor: str, rebuild: bool = False) -> dict:  # noqa: ANN001
    out = install(pack_id, demo_dir=svc.app.demo_dir, runtime=svc.helios, config=svc.config, actor=actor, rebuild=rebuild)
    out["extras"] = install_extras(svc, pack_id, actor)
    from semantic_forge.demo import seed
    out["seeded"] = seed.seed(svc, pack_id, actor)       # products, a second revision and pre-run checks
    return out


# ---------------------------------------------------------------------------- workspace helpers
def installed_ids(config) -> list[str]:  # noqa: ANN001
    return [p for p in (config.ui_values().get(INSTALLED_KEY) or []) if p in PACKS]


def remove_documents(svc, pack_id: str) -> int:  # noqa: ANN001
    """Take a pack's synthetic documents out of a workspace's index. Returns how many were removed."""
    if pack_id != "refinery":
        return 0
    from semantic_forge.demo.refinery import documents
    from semantic_forge.services.documents import DocumentService
    path = warehouse_path(svc.app.demo_dir, pack_id)
    if not path.exists():
        return 0
    try:
        index = DocumentService(svc).index()
    except Exception:  # noqa: BLE001 - an external index is not ours to change
        return 0
    return sum(1 for d in documents.build(path) if index.delete(d["id"]))


def forget_all(svc, actor: str) -> list[str]:  # noqa: ANN001
    """Delete every pack's synthetic warehouse and suite and unregister its connection."""
    ids = installed_ids(svc.config)
    for pack_id in PACKS:
        pack = PACKS[pack_id]()
        for f in (warehouse_path(svc.app.demo_dir, pack_id), svc.app.demo_dir / f"{pack_id}-suite.json"):
            f.unlink(missing_ok=True)
        svc.config.unregister_connection(pack.connection)
    _store_installed(svc.config, [], actor)
    return ids
