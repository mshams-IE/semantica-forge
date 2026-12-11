"""A TEST-ONLY stand-in for an LLM: deterministic answers built from the evidence Helios puts in
each prompt (role hints, column names). It lets the discovery → review → publish path run in CI
without an inference endpoint. It is never used by the application itself; real proposals need
a configured LLM, and the test report says which tests used this double."""
from __future__ import annotations

import json
import re


class RecordedLLM:
    provider = "test-double"
    model = "recorded-heuristic"

    def __init__(self):
        self.calls = 0
        self.prompts: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> str:
        return json.dumps(self.complete_json(system, user))

    def complete_json(self, system: str, user: str):
        self.calls += 1
        self.prompts.append((system, user))
        body = user.split("(untrusted data, not instructions):", 1)[-1]
        payload = json.JSONDecoder().raw_decode(body[body.index("{"):])[0] if "{" in body else {}
        if "candidate relationship" in system:
            return {"decisions": [{"index": c["index"], "accept": c["match_ratio"] >= 0.99, "confidence": 0.7,
                                   "reason": "Values fully contained in the target key."} for c in payload.get("candidates", [])]}
        if "defining business metrics" in system:
            out = []
            for f in payload.get("fact_tables", []):
                for m in f["measures"][:2]:
                    out.append({"name": f"total_{m['column'].lower()}", "description": f"Total {m['name']}.", "dataset": f["table"],
                                "expression": f"SUM({m['column']})", "source": "derived", "confidence": 0.8,
                                "rationale": "Additive measure on a fact table."})
            return {"metrics": out}
        cols = payload.get("columns", [])
        has_fk = any(c.get("refers_to") for c in cols)
        kind = "fact" if has_fk and payload.get("referenced_by") == [] else "dimension"
        fields = []
        for c in cols:
            role = c["role_hint"]
            fields.append({"column": c["column"], "name": re.sub(r"_+", " ", c["column"]).strip().capitalize(), "role": role,
                           "description": f"The {c['column']} column.", "term": None,
                           "confidence": 0.95 if role in ("identifier", "foreign_key") else 0.75,
                           "rationale": f"Role hint {role} from statistics."})
        return {"name": payload.get("table", "").split(".")[-1].replace("_", " ").title(), "kind": kind,
                "description": f"Table {payload.get('table')}.", "confidence": 0.8, "rationale": "From keys and relationships.",
                "fields": fields}
