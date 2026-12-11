"""Open Data Contract Standard (ODCS v3) contracts generated from a data product and the
Ossie model revision it is built on, validated against the vendored ODCS JSON schema."""
from __future__ import annotations

import json
from datetime import datetime, UTC
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

API_VERSION = "v3.1.0"
SCHEMA = Path(__file__).resolve().parent.parent / "schemas" / "odcs-json-schema-v3.json"
LOGICAL = {"String": "string", "Integer": "integer", "Decimal": "number", "Float": "number", "Boolean": "boolean",
           "Date": "date", "Time": "time", "DateTime": "timestamp", "DateTimeTz": "timestamp", "Opaque": "string"}
ODCS_STATUS = {"draft": "draft", "discovery": "draft", "review": "proposed", "approved": "proposed",
               "published": "active", "active": "active", "deprecated": "deprecated"}


@lru_cache
def _schema() -> dict:
    return json.loads(SCHEMA.read_text())


def validate(contract: dict) -> list[str]:
    import jsonschema
    validator = jsonschema.Draft201909Validator(_schema())
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '(root)'}: {e.message}"[:300] for e in validator.iter_errors(contract)]


def _quality(rule: dict) -> dict | None:
    kind = rule.get("rule")
    base = {"description": rule.get("description") or "", "type": "library"}
    if kind == "not_null":
        return base | {"metric": "nullValues", "mustBe": 0, "dimension": "completeness"}
    if kind == "unique":
        return base | {"metric": "duplicateValues", "mustBe": 0, "dimension": "uniqueness"}
    if kind == "row_count_min":
        return base | {"metric": "rowCount", "mustBeGreaterThanOrEqualTo": int(rule.get("value") or 1), "dimension": "completeness"}
    if kind == "valid_values":
        values = [v.strip() for v in str(rule.get("value") or "").split(",") if v.strip()]
        return base | {"metric": "invalidValues", "mustBe": 0, "arguments": {"validValues": values}, "dimension": "conformity"}
    return None


def build(product: dict, spec: dict, model_doc: dict, *, revision: str | None, version: int) -> dict[str, Any]:
    datasets = {d["name"]: d for d in model_doc.get("datasets", [])}
    chosen = [n for n in spec.get("datasets", []) if n in datasets]
    rules: dict[tuple[str, str | None], list[dict]] = {}
    for r in spec.get("quality", []):
        q = _quality(r)
        if q:
            rules.setdefault((r.get("dataset"), r.get("field") or None), []).append(q)
    schema = []
    for name in chosen:
        d = datasets[name]
        pk = d.get("primary_key") or []
        props = []
        for f in d.get("fields", []):
            prop: dict[str, Any] = {"name": f["name"], "logicalType": LOGICAL.get(f.get("datatype", ""), "string"),
                                    "physicalName": f["name"], "businessName": f.get("label") or f["name"],
                                    "description": f.get("description") or ""}
            if f["name"] in pk:
                prop["primaryKey"] = True
                prop["primaryKeyPosition"] = pk.index(f["name"]) + 1
            q = rules.get((name, f["name"]))
            if q:
                prop["quality"] = q
            props.append(prop)
        obj: dict[str, Any] = {"name": name, "physicalName": d.get("source", name), "physicalType": "table", "logicalType": "object",
                               "description": d.get("description") or "", "properties": props}
        rel = [{"type": "foreignKey", "from": f"{r['from']}.{fc}", "to": f"{r['to']}.{tc}"}
               for r in model_doc.get("relationships", []) if r["from"] == name and r["to"] in chosen
               for fc, tc in zip(r["from_columns"], r["to_columns"], strict=False)]
        if rel:
            obj["relationships"] = rel
        q = rules.get((name, None))
        if q:
            obj["quality"] = q
        schema.append(obj)
    metrics = [m for m in model_doc.get("metrics", []) if m["name"] in set(spec.get("metrics", []))]
    sla = []
    fr = spec.get("freshness") or {}
    if fr.get("value"):
        sla.append({"property": "frequency", "value": int(fr["value"]), "unit": fr.get("unit", "h"),
                    "element": ",".join(chosen) or None})
    if spec.get("retention_days"):
        sla.append({"property": "retention", "value": int(spec["retention_days"]), "unit": "d"})
    sla = [{k: v for k, v in s.items() if v is not None} for s in sla]
    members = [{"username": u, "role": role} for u, role in ((product.get("owner"), "owner"), (product.get("steward"), "data steward")) if u]
    contract: dict[str, Any] = {
        "apiVersion": API_VERSION, "kind": "DataContract", "id": f"urn:datacontract:{product['id']}",
        "name": product["name"], "version": f"{version}.0.0", "status": ODCS_STATUS.get(product.get("status", "draft"), "draft"),
        "domain": product.get("domain") or None, "dataProduct": product["id"],
        "description": {"purpose": spec.get("purpose") or product.get("description") or "",
                        "usage": spec.get("usage") or "Query through Semantic Forge or MCP; Helios compiles SQL from the approved semantic model, and Impala runs it as the caller.",
                        "limitations": spec.get("limitations") or ""},
        "schema": schema,
        "team": {"name": product.get("domain") or product["name"], "members": members} if members else None,
        "roles": [{"role": r.get("role"), "access": r.get("access", "read"), "description": r.get("description", "")}
                  for r in spec.get("access", []) if r.get("role")] or None,
        "slaProperties": sla or None,
        "tags": spec.get("tags") or None,
        "customProperties": [
            {"property": "semanticModel", "value": product["model_id"]},
            {"property": "ossieRevision", "value": revision or "active"},
            {"property": "metrics", "value": json.dumps([{"name": m["name"], "description": m.get("description", ""),
                                                          "expression": m["expression"]["dialects"][0]["expression"]} for m in metrics])},
            {"property": "businessRules", "value": json.dumps(spec.get("business_rules") or [])},
            {"property": "consumers", "value": json.dumps(spec.get("consumers") or [])},
            {"property": "materialization", "value": (spec.get("materialization") or {}).get("mode", "none")},
            {"property": "generatedBy", "value": "Semantic Forge"},
        ],
        "contractCreatedTs": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    return {k: v for k, v in contract.items() if v not in (None, "", [])}


def to_yaml(contract: dict) -> str:
    return yaml.safe_dump(contract, sort_keys=False, allow_unicode=True, width=120)
