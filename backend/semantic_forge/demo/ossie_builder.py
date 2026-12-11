"""Small helpers to write curated Apache Ossie documents in the shape Helios publishes.

Used only for the demo packs' *curated reference models* (reviewed by hand, labelled
"curated" in their provenance). Models discovered from real data come from Helios's
own proposal and publication pipeline, never from here.
"""
from __future__ import annotations

import json
from typing import Any

from helios_cortex.ossie.format import SPEC_VERSION, VENDOR


def _ext(data: dict[str, Any]) -> list[dict[str, str]]:
    return [{"vendor_name": VENDOR, "data": json.dumps(data, separators=(",", ":"))}]


def field(name: str, label: str, description: str, datatype: str, role: str, *,
          synonyms: tuple[str, ...] = (), time: bool = False, sensitive: bool = False) -> dict[str, Any]:
    f: dict[str, Any] = {
        "name": name,
        "expression": {"dialects": [{"dialect": "ANSI_SQL", "expression": name}]},
        "label": label,
        "description": description,
        "datatype": datatype,
    }
    if role in ("dimension", "identifier", "time"):
        f["dimension"] = {"is_time": time or role == "time"}
    f["ai_context"] = {"synonyms": [label, *synonyms]}
    f["custom_extensions"] = _ext({"role": role, "confidence": 1.0, "source": "curated",
                                   **({"classification": "sensitive"} if sensitive else {})})
    return f


def dataset(name: str, source: str, description: str, kind: str, fields: list[dict], *,
            primary_key: list[str] | None = None, synonyms: tuple[str, ...] = ()) -> dict[str, Any]:
    d: dict[str, Any] = {"name": name, "source": source, "description": description,
                         "custom_extensions": _ext({"kind": kind, "confidence": 1.0, "source": "curated"})}
    if primary_key:
        d["primary_key"] = primary_key
    d["fields"] = fields
    if synonyms:
        d["ai_context"] = {"synonyms": list(synonyms)}
    return d


def relationship(frm: str, from_cols: list[str], to: str, to_cols: list[str], *, match_ratio: float | None = None,
                 cardinality: str = "many_to_one") -> dict[str, Any]:
    return {"name": f"{frm}__{'_'.join(from_cols).lower()}__{to}", "from": frm, "to": to,
            "from_columns": from_cols, "to_columns": to_cols,
            "custom_extensions": _ext({"source": "curated", "confidence": 1.0, "cardinality": cardinality,
                                       **({"match_ratio": match_ratio} if match_ratio is not None else {})})}


def metric(name: str, expression: str, description: str, dataset_ref: str, *, datatype: str = "Decimal",
           synonyms: tuple[str, ...] = (), critical: bool = False) -> dict[str, Any]:
    return {"name": name, "expression": {"dialects": [{"dialect": "ANSI_SQL", "expression": expression}]},
            "description": description, "datatype": datatype,
            "ai_context": {"synonyms": [name.replace("_", " ").title(), *synonyms]},
            "custom_extensions": _ext({"dataset": dataset_ref, "source": "curated", "confidence": 1.0,
                                       **({"critical": True} if critical else {})})}


def document(name: str, description: str, datasets: list, relationships: list, metrics: list,
             instructions: str) -> dict[str, Any]:
    return {"version": SPEC_VERSION, "name": name, "description": description,
            "ai_context": {"instructions": instructions},
            "datasets": datasets, "relationships": relationships, "metrics": metrics}
