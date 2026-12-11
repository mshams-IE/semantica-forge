"""Refinery Intelligence demo pack: synthetic, realistically structured SAP PM and
PI System data in DuckDB.

Everything is generated from a fixed seed, so the structure, identifiers and failure
patterns are identical on every install; timestamps are anchored to the install date so
"last 30 days" and "overdue" stay meaningful. Nothing here is real plant data, and the
thresholds are illustrative engineering limits, not operating guidance.

Deliberate imperfections, so discovery has something real to find:
* two PI elements reference SAP equipment that was decommissioned (orphan keys);
* about 2% of PI readings carry quality "Bad";
* SAP column names are the cryptic originals (EQUNR, TPLNR, AUFNR...).
"""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from pathlib import Path

SCHEMA = "refinery"
SEED = 20261211

UNITS = [
    ("CDU-1", "Crude Distillation Unit 1", "Atmospheric distillation", 120000),
    ("VDU-1", "Vacuum Distillation Unit 1", "Vacuum distillation", 55000),
    ("FCC-1", "Fluid Catalytic Cracker 1", "Conversion", 45000),
    ("HDS-1", "Diesel Hydrotreater 1", "Treating", 40000),
    ("REF-1", "Catalytic Reformer 1", "Conversion", 30000),
    ("UTL-1", "Utilities and Offsites", "Utilities", 0),
]
SYSTEMS = [("FEED", "Feed system"), ("PROD", "Product rundown"), ("COOL", "Cooling water"), ("UTIL", "Utility supply")]
TYPES = {
    "PUMP": [("Flowserve", "HPX 3x4-13"), ("Sulzer", "OHH 4x6-15"), ("KSB", "RPH 80-315")],
    "COMPRESSOR": [("Atlas Copco", "GA 160 VSD"), ("Elliott", "29M6I")],
    "HEAT_EXCHANGER": [("Alfa Laval", "Compabloc CP40"), ("Kelvion", "Shell-tube TEMA AES")],
    "MOTOR": [("ABB", "M3BP 315"), ("Siemens", "SIMOTICS SD 1LE5")],
}
PREFIX = {"PUMP": "P", "COMPRESSOR": "K", "HEAT_EXCHANGER": "E", "MOTOR": "M"}
ATTRIBUTES = {  # attribute -> (uom, PI tag suffix, base, noise, high, high-high), per equipment type
    "PUMP": [("bearing_temperature", "degC", "BRG_TEMP", 62, 3, 85, 95), ("vibration", "mm/s", "VIB", 2.4, 0.4, 7.1, 11.0),
             ("discharge_pressure", "bar", "DISCH_P", 14.0, 0.6, 18.0, 20.0)],
    "COMPRESSOR": [("bearing_temperature", "degC", "BRG_TEMP", 70, 3, 95, 105), ("vibration", "mm/s", "VIB", 3.0, 0.5, 9.0, 12.5),
                   ("discharge_pressure", "bar", "DISCH_P", 9.5, 0.4, 12.0, 13.5)],
    "HEAT_EXCHANGER": [("outlet_temperature", "degC", "OUT_TEMP", 140, 4, 175, 190)],
    "MOTOR": [("winding_temperature", "degC", "WDG_TEMP", 78, 3, 120, 135), ("vibration", "mm/s", "VIB", 1.8, 0.3, 4.5, 7.1)],
}
DAMAGE = {"PUMP": ["BEARING", "SEAL_LEAK", "CAVITATION", "MISALIGNMENT"], "COMPRESSOR": ["BEARING", "VALVE_WEAR", "SURGE"],
          "HEAT_EXCHANGER": ["FOULING", "TUBE_LEAK"], "MOTOR": ["ELECTRICAL", "BEARING", "OVERHEATING"]}
DRIFTING = 4      # equipment whose bearing temperature trends above the high limit in the last week


def build(path: Path, *, today: date | None = None, days: int = 30) -> dict[str, int]:
    import duckdb

    rng = random.Random(SEED)
    today = today or date.today()
    end = datetime(today.year, today.month, today.day)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = duckdb.connect(str(path))
    con.execute(f"CREATE SCHEMA {SCHEMA}")

    # ---------------------------------------------------------------- SAP: plants, functional locations
    con.execute(f"""CREATE TABLE {SCHEMA}.production_unit (unit_id VARCHAR PRIMARY KEY, unit_name VARCHAR,
                    process_area VARCHAR, design_capacity_bpd INTEGER)""")
    con.executemany(f"INSERT INTO {SCHEMA}.production_unit VALUES (?,?,?,?)", UNITS)
    floc = []
    for unit_id, unit_name, *_ in UNITS:
        for code, text in SYSTEMS:
            floc.append((f"RF01-{unit_id.replace('-', '')}-{code}", f"{unit_name} / {text}", unit_id, "RF01"))
    con.execute(f"""CREATE TABLE {SCHEMA}.sap_iflot (TPLNR VARCHAR PRIMARY KEY, PLTXT VARCHAR, unit_id VARCHAR, IWERK VARCHAR)""")
    con.executemany(f"INSERT INTO {SCHEMA}.sap_iflot VALUES (?,?,?,?)", floc)

    # ---------------------------------------------------------------- SAP: equipment master
    equipment = []
    counters = {k: 100 for k in PREFIX}
    equnr = 10004000
    for tplnr, _, unit_id, _ in floc:
        for _ in range(rng.randint(2, 4)):
            etype = rng.choices(list(TYPES), weights=[5, 1, 2, 2])[0]
            counters[etype] += 1
            maker, model = rng.choice(TYPES[etype])
            tag = f"{PREFIX[etype]}-{counters[etype]}{rng.choice('AB')}"
            equnr += rng.randint(3, 17)
            crit = rng.choices("ABC", weights=[2, 5, 3])[0]
            inst = date(2004, 1, 1) + timedelta(days=rng.randint(0, 6800))
            equipment.append((str(equnr), f"{_label(etype)} {tag}", etype, maker, model, tplnr, crit, inst, "INST", tag, unit_id))
    decommissioned = [equipment.pop(rng.randrange(len(equipment))) for _ in range(2)]
    con.execute(f"""CREATE TABLE {SCHEMA}.sap_equi (EQUNR VARCHAR PRIMARY KEY, EQKTX VARCHAR, EQART VARCHAR,
                    HERST VARCHAR, TYPBZ VARCHAR, TPLNR VARCHAR, ABCKZ VARCHAR, INBDT DATE, STATUS VARCHAR)""")
    con.executemany(f"INSERT INTO {SCHEMA}.sap_equi VALUES (?,?,?,?,?,?,?,?,?)", [e[:9] for e in equipment])

    # ---------------------------------------------------------------- engineering thresholds (approved limits)
    thresholds = []
    for e in equipment:
        for attr, uom, _, _base, _, hi, hihi in ATTRIBUTES[e[2]]:
            doc = f"ENG-LIM-{e[3][:3].upper()}-{e[2][:4]}-{rng.randint(10, 99)}"
            thresholds.append((e[0], attr, uom, float(hi), float(hihi), doc, date(2023, 1, 1)))
    con.execute(f"""CREATE TABLE {SCHEMA}.equipment_threshold (equnr VARCHAR, attribute VARCHAR, uom VARCHAR,
                    high_limit DOUBLE, high_high_limit DOUBLE, approved_doc VARCHAR, valid_from DATE)""")
    con.executemany(f"INSERT INTO {SCHEMA}.equipment_threshold VALUES (?,?,?,?,?,?,?)", thresholds)

    # ---------------------------------------------------------------- SAP: maintenance work orders (3 years)
    orders = []
    aufnr = 4000100
    start = today - timedelta(days=3 * 365)
    for e in equipment:
        n = rng.randint(4, 16) + (6 if e[6] == "A" else 0)
        for _ in range(n):
            aufnr += 1
            auart = rng.choices(["PM01", "PM02", "PM03"], weights=[3, 5, 2])[0]
            created = start + timedelta(days=rng.randint(0, 3 * 365))
            planned = created + timedelta(days=rng.randint(3, 45))
            open_ = planned > today - timedelta(days=60) and rng.random() < 0.55
            status = rng.choice(["CRTD", "REL"]) if open_ else rng.choice(["TECO", "CLSD"])
            actual = None if open_ else planned + timedelta(days=rng.randint(-5, 20))
            damage = rng.choice(DAMAGE[e[2]]) if auart == "PM01" else None
            cost = round(rng.lognormvariate(8.2 if auart == "PM01" else 7.0, 0.7), 2)
            prio = rng.choices("1234", weights=[1, 3, 4, 2])[0]
            orders.append((str(aufnr), e[0], auart, prio, status, created, planned, actual, damage, cost, "EUR"))
    con.execute(f"""CREATE TABLE {SCHEMA}.sap_aufk (AUFNR VARCHAR PRIMARY KEY, EQUNR VARCHAR, AUART VARCHAR,
                    PRIOK VARCHAR, STATUS VARCHAR, ERDAT DATE, GLTRP DATE, GETRI DATE, DAMAGE_CODE VARCHAR,
                    COST DECIMAL(12,2), WAERS VARCHAR)""")
    con.executemany(f"INSERT INTO {SCHEMA}.sap_aufk VALUES (?,?,?,?,?,?,?,?,?,?,?)", orders)

    # ---------------------------------------------------------------- PI Asset Framework and tags
    instrumented = [e for e in equipment if rng.random() < 0.85] + decommissioned  # orphans keep their EQUNR
    elements, tags = [], []
    for i, e in enumerate(instrumented, start=1):
        eid = f"AF-{i:05d}"
        elements.append((eid, f"\\\\RF01\\{e[10]}\\{e[9]}", e[9], e[2].title().replace("_", " "), e[0]))
        for attr, uom, suffix, base, noise, _hi, _hihi in ATTRIBUTES[e[2]]:
            tags.append((f"RF01.{e[9]}.{suffix}", eid, attr, uom, "Float32", base, noise))
    con.execute(f"""CREATE TABLE {SCHEMA}.pi_af_element (element_id VARCHAR PRIMARY KEY, element_path VARCHAR,
                    element_name VARCHAR, template VARCHAR, sap_equnr VARCHAR)""")
    con.executemany(f"INSERT INTO {SCHEMA}.pi_af_element VALUES (?,?,?,?,?)", elements)
    con.execute(f"""CREATE TABLE {SCHEMA}.pi_point (tag VARCHAR PRIMARY KEY, element_id VARCHAR, attribute VARCHAR,
                    engunits VARCHAR, pointtype VARCHAR)""")
    con.executemany(f"INSERT INTO {SCHEMA}.pi_point VALUES (?,?,?,?,?)", [t[:5] for t in tags])

    # ---------------------------------------------------------------- PI archive: hourly readings
    con.execute("CREATE TEMP TABLE tag_profile (tag VARCHAR, base DOUBLE, noise DOUBLE, drift DOUBLE)")
    pumps = [e for e in instrumented if e[2] == "PUMP" and e not in decommissioned]
    drifting = {e[9] for e in rng.sample(pumps, DRIFTING)}
    profile = []
    for tag, _, attr, _, _, base, noise in tags:
        etag = tag.split(".")[1]
        drift = 30.0 if (etag in drifting and attr == "bearing_temperature") else 0.0
        profile.append((tag, base, noise, drift))
    con.executemany("INSERT INTO tag_profile VALUES (?,?,?,?)", profile)
    hours = days * 24
    con.execute(f"""CREATE TABLE {SCHEMA}.pi_archive AS
        SELECT p.tag,
               TIMESTAMP '{end:%Y-%m-%d %H:%M:%S}' - INTERVAL (h) HOUR AS ts,
               ROUND(p.base
                     + p.noise * ((hash(p.tag || h::VARCHAR) % 2000) / 1000.0 - 1.0)
                     + p.noise * 0.6 * sin(h / 24.0 * 2 * pi())
                     + CASE WHEN h < 168 THEN p.drift * (168 - h) / 168.0 ELSE 0 END, 3) AS value,
               CASE WHEN hash(p.tag || 'q' || h::VARCHAR) % 100 < 2 THEN 'Bad'
                    WHEN hash(p.tag || 'q' || h::VARCHAR) % 100 < 4 THEN 'Questionable' ELSE 'Good' END AS quality
        FROM tag_profile p, range(0, {hours}) AS r(h)""")

    # ---------------------------------------------------------------- engineering documents (metadata only)
    docs, n = [], 0
    for etype, makers in TYPES.items():
        for maker, model in makers:
            for kind in ("Installation, operation and maintenance manual", "Maintenance procedure", "Engineering specification"):
                n += 1
                docs.append((f"DOC-{n:04d}", f"{maker} {model} — {kind}", kind, maker, model, etype,
                             f"Rev {rng.choice('BCDE')}", date(2018 + rng.randint(0, 6), rng.randint(1, 12), 1), None))
    con.execute(f"""CREATE TABLE {SCHEMA}.engineering_document (doc_id VARCHAR PRIMARY KEY, title VARCHAR, doc_type VARCHAR,
                    manufacturer VARCHAR, model_number VARCHAR, asset_type VARCHAR, revision VARCHAR, valid_from DATE, valid_to DATE)""")
    con.executemany(f"INSERT INTO {SCHEMA}.engineering_document VALUES (?,?,?,?,?,?,?,?,?)", docs)

    # ---------------------------------------------------------------- curated views (logical, no copies)
    con.execute(f"""CREATE VIEW {SCHEMA}.v_equipment_reading AS
        SELECT a.tag, a.ts, CAST(a.ts AS DATE) AS reading_date, a.value, a.quality, p.attribute, p.engunits AS uom,
               el.sap_equnr AS equnr, t.high_limit, t.high_high_limit,
               CASE WHEN a.value > t.high_limit THEN 1 ELSE 0 END AS above_high,
               CASE WHEN a.value > t.high_high_limit THEN 1 ELSE 0 END AS above_high_high
        FROM {SCHEMA}.pi_archive a
        JOIN {SCHEMA}.pi_point p ON p.tag = a.tag
        JOIN {SCHEMA}.pi_af_element el ON el.element_id = p.element_id
        LEFT JOIN {SCHEMA}.equipment_threshold t ON t.equnr = el.sap_equnr AND t.attribute = p.attribute
        WHERE a.quality <> 'Bad'""")
    counts = {t: con.execute(f"SELECT COUNT(*) FROM {SCHEMA}.{t}").fetchone()[0]
              for t in ("production_unit", "sap_iflot", "sap_equi", "equipment_threshold", "sap_aufk",
                        "pi_af_element", "pi_point", "pi_archive", "engineering_document")}
    con.close()
    return counts


def _label(etype: str) -> str:
    return {"PUMP": "Pump", "COMPRESSOR": "Compressor", "HEAT_EXCHANGER": "Heat exchanger", "MOTOR": "Motor"}[etype]


if __name__ == "__main__":
    import sys
    print(build(Path(sys.argv[1] if len(sys.argv) > 1 else "refinery.duckdb")))
