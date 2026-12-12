"""Demo content so every module opens to something meaningful.

Per pack: a second model revision (one added metric, so the registry's diff and rollback have
history), two data products (one published with a contract, quality rules and a pinned revision;
one waiting in review), and pre-run governance checks (the reference evaluation, a schema-drift
scan and the published product's quality rules). The approval trail uses two labelled demo users,
``demo-modeler`` and ``demo-reviewer``, so separation of duties is shown working. Idempotent.
"""
from __future__ import annotations

import json
import logging

from semantic_forge.demo.ossie_builder import metric
from semantic_forge.security.identity import Identity, Role

log = logging.getLogger(__name__)

MODELER = Identity("demo-modeler", frozenset({Role.MODELER, Role.CONSUMER}), "demo-seed")
REVIEWER = Identity("demo-reviewer", frozenset({Role.REVIEWER, Role.CONSUMER}), "demo-seed")

REVISION_2 = {
    "refinery": (metric("emergency_work_order_count", "SUM(CASE WHEN sap_aufk.PRIOK = '1' THEN 1 ELSE 0 END)",
                        "Emergency maintenance orders (priority 1).", "refinery.sap_aufk", datatype="Integer",
                        synonyms=("emergencies", "urgent orders", "priority 1 orders")),
                 "Added emergency_work_order_count (priority 1 orders) after the reliability review."),
    "telecom": (metric("major_outage_count", "SUM(CASE WHEN network_outage.customers_affected >= 5000 THEN 1 ELSE 0 END)",
                       "Outages affecting 5,000 or more customers.", "telecom.network_outage", datatype="Integer",
                       synonyms=("major outages", "large outages", "major incidents")),
                "Added major_outage_count (5,000+ customers) for the regulator report."),
}

PRODUCTS = {
    "refinery": [
        {"id": "pump-reliability", "name": "Pump reliability", "domain": "Maintenance & reliability", "target": "published",
         "purpose": "Pump health for reliability engineers and agents: limit exceedances, corrective work and failure modes per pump.",
         "datasets": ["sap_equi", "sap_aufk", "v_equipment_reading", "sap_iflot", "production_unit"],
         "metrics": ["readings_above_high_limit", "readings_above_high_high_limit", "corrective_work_order_count", "corrective_maintenance_cost"],
         "steward": "reliability-steward", "freshness": {"value": 1, "unit": "h"},
         "access": [{"role": "consumer", "access": "read", "description": "Reliability engineers, planners and approved agents"}],
         "quality": [{"dataset": "sap_equi", "field": "EQUNR", "rule": "unique", "description": "One master record per equipment number"},
                     {"dataset": "sap_equi", "field": "EQART", "rule": "not_null", "description": "Every equipment has a type"},
                     {"dataset": "sap_aufk", "field": "", "rule": "row_count_min", "value": "100", "description": "Maintenance history is loaded"}],
         "examples": ["Which pumps had bearing temperature readings above their approved high limit in the last 7 days?",
                      "What are the most common failure modes on pumps?"]},
        {"id": "maintenance-backlog", "name": "Maintenance backlog", "domain": "Maintenance & reliability", "target": "review",
         "purpose": "Open and overdue work by criticality and production unit, for weekly planning.",
         "datasets": ["sap_aufk", "sap_equi", "sap_iflot", "production_unit"],
         "metrics": ["open_work_order_count", "overdue_work_order_count", "maintenance_cost"],
         "steward": "planning-steward", "freshness": {"value": 24, "unit": "h"},
         "access": [{"role": "consumer", "access": "read", "description": "Maintenance planners"}],
         "quality": [{"dataset": "sap_aufk", "field": "AUFNR", "rule": "unique", "description": "Order numbers are unique"}],
         "examples": ["How many overdue work orders does each criticality class have?"]},
    ],
    "telecom": [
        {"id": "network-availability", "name": "Network availability", "domain": "Network operations", "target": "published",
         "purpose": "Cell availability, congestion and outage impact by region and site, for NOC managers and agents.",
         "datasets": ["cell_kpi_hourly", "network_cell", "network_site", "network_outage"],
         "metrics": ["cell_availability_pct", "congested_hours", "outage_count", "outage_minutes", "customers_affected"],
         "steward": "noc-steward", "freshness": {"value": 1, "unit": "h"},
         "access": [{"role": "consumer", "access": "read", "description": "NOC, operations management and approved agents"}],
         "quality": [{"dataset": "network_site", "field": "site_id", "rule": "unique", "description": "Site ids are unique"},
                     {"dataset": "network_site", "field": "region", "rule": "valid_values", "value": "NORTH,SOUTH,CENTRAL,COAST",
                      "description": "Regions follow the operating model"}],
         "examples": ["Which regions had the lowest cell availability?"]},
        {"id": "customer-impact", "name": "Customer impact", "domain": "Customer experience", "target": "review",
         "purpose": "Customers affected and ticket resolution times, for the customer-experience council.",
         "datasets": ["network_outage", "trouble_ticket", "network_site"],
         "metrics": ["customers_affected", "mttr_hours"],
         "steward": "cx-steward", "freshness": {"value": 24, "unit": "h"},
         "access": [{"role": "consumer", "access": "read", "description": "Customer-experience analysts"}],
         "quality": [], "examples": ["How many customers were affected by outages, by cause?"]},
    ],
}


def seed(svc, pack_id: str, actor: str) -> dict:  # noqa: ANN001
    out: dict = {}
    for label, fn in (("revision", _revision), ("products", _products), ("checks", _checks)):
        try:
            out[label] = fn(svc, pack_id, actor)
        except Exception as exc:  # noqa: BLE001 - demo content is optional; the pack works without it
            log.warning("demo seed %s for %s failed: %s", label, pack_id, exc)
            out[label] = f"skipped: {exc}"
    return out


def _revision(svc, pack_id: str, actor: str) -> str | None:  # noqa: ANN001
    from semantic_forge.services import registry
    if pack_id not in REVISION_2:
        return None
    revs = registry.revisions(svc, pack_id)
    if len(revs.get("revisions", [])) > 1:
        return None
    doc = json.loads(registry.document(svc, pack_id, None, "json"))
    added, note = REVISION_2[pack_id]
    if any(m["name"] == added["name"] for m in doc.get("metrics", [])):
        return None
    doc["metrics"] = [*doc["metrics"], added]
    reg = svc.helios.registry()
    model = reg.registered_model(pack_id)
    source = model.model.data_sources[0].data_source_id
    out = registry.import_model(svc, text=json.dumps(doc), model_id=pack_id, name=model.model.name, data_source_id=source, actor=MODELER.username)
    svc.audit.record(MODELER.username, "registry.revision.published", target=pack_id, details={"revision": out["revision"], "note": note})
    return out["revision"]


def _products(svc, pack_id: str, actor: str) -> list[str]:  # noqa: ANN001
    from semantic_forge.db import DataProduct
    from semantic_forge.services.products import ProductService
    ps = ProductService(svc)
    made = []
    for spec in PRODUCTS.get(pack_id, []):
        with svc.db.session() as s:
            if s.get(DataProduct, spec["id"]):
                continue
        p = ps.create(MODELER, {"id": spec["id"], "name": spec["name"], "domain": spec["domain"], "model_id": pack_id,
                                "owner": actor or MODELER.username, "steward": spec["steward"], "purpose": spec["purpose"],
                                "datasets": spec["datasets"], "metrics": spec["metrics"], "tags": ["demo"]})
        with svc.db.session() as s:
            row = s.get(DataProduct, spec["id"])
            full = dict(row.spec)
            full.update(freshness=spec["freshness"], access=spec["access"], quality=spec["quality"], example_questions=spec["examples"])
            row.spec = full
            row.row_version += 1
        for to, who in (("discovery", MODELER), ("review", MODELER), ("approved", REVIEWER), ("published", REVIEWER)):
            p = ps.get(spec["id"])
            if p["status"] == spec["target"]:
                break
            ps.transition(who, spec["id"], p["row_version"], to, note="demo pack")
        made.append(spec["id"])
    return made


def _checks(svc, pack_id: str, actor: str) -> dict:  # noqa: ANN001
    from semantic_forge.services.governance import GovernanceService
    gs = GovernanceService(svc)
    who = Identity(actor or "demo-reviewer", frozenset({Role.ADMIN}), "demo-seed")
    done = {}
    if not gs.history("evaluation", f"{pack_id}-demo", 1):
        done["evaluation"] = gs.evaluate(who, f"{pack_id}-demo", baseline=True)["status"]
    if not gs.history("drift", pack_id, 1):
        done["drift"] = gs.drift(who, pack_id)["status"]
    for spec in PRODUCTS.get(pack_id, []):
        if spec["target"] == "published" and not gs.history("quality", spec["id"], 1):
            done[f"quality:{spec['id']}"] = gs.quality(who, spec["id"])["status"]
    return done
