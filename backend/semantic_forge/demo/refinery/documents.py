"""Synthetic document corpus for the Refinery Intelligence pack.

Generated from the demo warehouse so the identifiers in the text are the ones in the data:
manuals per equipment model, inspection reports and reliability notes per equipment, and
two deliberate traps: a report about decommissioned equipment (its number is no longer in
the equipment master) and a note that mentions a tag that does not exist. Nothing here is real
plant documentation; limits quoted are the demo's illustrative values.
"""
from __future__ import annotations

import random
from pathlib import Path

RESTRICTED = ["modeler", "reviewer"]          # engineering specifications
OPEN = ["consumer"]


def build(warehouse: Path) -> list[dict]:
    import duckdb
    rng = random.Random(4417)
    con = duckdb.connect(str(warehouse), read_only=True)
    try:
        meta = con.execute("SELECT doc_id, title, doc_type, manufacturer, model_number, asset_type, revision, valid_from "
                           "FROM refinery.engineering_document ORDER BY doc_id").fetchall()
        equi = con.execute("SELECT EQUNR, EQKTX, EQART, HERST, TYPBZ, ABCKZ, TPLNR FROM refinery.sap_equi ORDER BY EQUNR").fetchall()
        drift = [r[0] for r in con.execute(
            "SELECT equnr FROM refinery.v_equipment_reading WHERE attribute = 'bearing_temperature' AND above_high "
            "AND ts >= (SELECT max(ts) FROM refinery.v_equipment_reading) - INTERVAL 7 DAY GROUP BY equnr ORDER BY count(*) DESC").fetchall()]
        orphans = [r[0] for r in con.execute(
            "SELECT e.sap_equnr FROM refinery.pi_af_element e LEFT JOIN refinery.sap_equi q ON q.EQUNR = e.sap_equnr "
            "WHERE q.EQUNR IS NULL ORDER BY 1").fetchall()]
        limits = {(r[0], r[1]): (r[2], r[3], r[4]) for r in con.execute(
            "SELECT equnr, attribute, high_limit, high_high_limit, approved_doc FROM refinery.equipment_threshold").fetchall()}
    finally:
        con.close()
    docs: list[dict] = []
    for doc_id, title, kind, maker, model, etype, rev, valid in meta:
        sample = [e for e in equi if e[3] == maker and e[4] == model][:3]
        installed = ", ".join(f"{e[1]} (equipment {e[0]})" for e in sample) or "none at this site"
        body = (f"{title}. {rev}, valid from {valid}.\n\n"
                f"Applies to {maker} {model} ({etype.replace('_', ' ').lower()}). Installed examples: {installed}.\n\n")
        if kind.startswith("Installation"):
            body += ("Section 4, Operation: check bearing housing temperature and overall vibration every shift. "
                     "A steady rise in bearing temperature with normal load usually indicates lubrication breakdown or misalignment. "
                     "Section 7, Maintenance: replace mechanical seals at the first sign of leakage; record the damage code on the work order.")
        elif kind.startswith("Maintenance"):
            body += ("Procedure: isolate and drain, lock out the driver, inspect the bearing and seal faces, verify coupling alignment within "
                     "0.05 mm, reassemble and run in for two hours while trending bearing temperature and vibration.")
        else:
            body += ("Engineering specification. Design and alarm limits are approved here and transcribed into the equipment threshold table. "
                     "Changes require management of change approval.")
        docs.append({"id": doc_id, "title": title, "doc_type": kind, "source": "Engineering document library (synthetic)",
                     "acl": RESTRICTED if kind == "Engineering specification" else OPEN, "body": body, "updated": str(valid)})
    by_no = {e[0]: e for e in equi}
    picks = drift[:4] + [e[0] for e in rng.sample(equi, 8)]
    for n, equnr in enumerate(dict.fromkeys(picks), start=1):
        e = by_no[equnr]
        is_drift = equnr in drift[:4]
        lim = limits.get((equnr, "bearing_temperature"))
        body = (f"Inspection report IR-{2400 + n} for {e[1]} (equipment {equnr}, {e[3]} {e[4]}), functional location {e[6]}, criticality {e[5]}.\n\n")
        if is_drift and lim:
            body += (f"Finding: bearing temperature trending upward over the past week against an approved high limit of {lim[0]:g} degC "
                     f"(document {lim[2]}). Oil sample darkened. Recommendation: raise a corrective order, check lubrication and alignment, "
                     "and increase monitoring to hourly until resolved.")
        else:
            body += "Finding: no abnormal condition. Seal dry, vibration within normal band, guards in place. Next inspection in 90 days."
        docs.append({"id": f"IR-{2400 + n}", "title": f"Inspection report — {e[1]}", "doc_type": "Inspection report",
                     "source": "Inspection records (synthetic)", "acl": OPEN, "body": body, "updated": "2026-11-0" + str(1 + n % 9)})
        if is_drift:
            docs.append({"id": f"RN-{700 + n}", "title": f"Reliability note — bearing temperature on {e[1]}", "doc_type": "Reliability note",
                         "source": "Reliability engineering notes (synthetic)", "acl": OPEN, "updated": "2026-12-01",
                         "body": (f"Equipment {equnr} ({e[1]}) shows the same signature as the 2025 failures on {e[3]} {e[4]} units: "
                                  "a slow bearing temperature climb preceding seal failure by two to three weeks. "
                                  "Suggest planning a bearing replacement before the next turnaround.")})
    if orphans:
        docs.append({"id": "IR-2399", "title": "Inspection report — decommissioned feed pump", "doc_type": "Inspection report",
                     "source": "Inspection records (synthetic)", "acl": OPEN, "updated": "2024-03-12",
                     "body": (f"Final inspection before decommissioning of equipment {orphans[0]}. The historian element still points at this "
                              "equipment number although the equipment master record has been removed.")})
    docs.append({"id": "RN-0001", "title": "Reliability note — spare pump P-999Z", "doc_type": "Reliability note",
                 "source": "Reliability engineering notes (synthetic)", "acl": OPEN, "updated": "2026-10-15",
                 "body": "Spare pump P-999Z (equipment 99999999) is kept in the warehouse store; it is not installed and has no master record."})
    return docs
