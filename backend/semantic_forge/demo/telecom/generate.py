"""Telecommunications — Network Intelligence demo pack: synthetic sites, cells, equipment,
hourly performance counters, alarms, outages and trouble tickets in DuckDB.

Seeded, so identifiers and patterns are the same on every install; timestamps are anchored
to the install date. A handful of sites carry a congestion pattern and one region a storm
outage, so questions have something real to find. Nothing here is real network data.
"""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from pathlib import Path

SCHEMA = "telecom"
SEED = 7341
REGIONS = [("NORTH", ["Alder", "Birch", "Cedar"]), ("CENTRAL", ["Delta", "Elm", "Fir"]), ("SOUTH", ["Gale", "Harbor", "Iris"]),
           ("COAST", ["Juniper", "Kelp", "Lagoon"])]
VENDORS = [("Ericsson", "AIR 6449"), ("Nokia", "AirScale"), ("Huawei", "AAU5613"), ("Samsung", "MT6413")]
ALARMS = [("LINK_DOWN", "critical"), ("POWER_FAIL", "critical"), ("HIGH_TEMP", "major"), ("VSWR", "major"),
          ("SYNC_LOSS", "minor"), ("FAN_FAIL", "minor")]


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
    sites, cells, equipment = [], [], []
    n = 0
    for region, cities in REGIONS:
        for city in cities:
            for _ in range(rng.randint(4, 7)):
                n += 1
                sid = f"S{n:04d}"
                vendor, model = rng.choice(VENDORS)
                stype = rng.choices(["macro", "small_cell"], weights=[3, 1])[0]
                sites.append((sid, f"{city} {sid}", region, city, stype, vendor, date(2015 + rng.randint(0, 9), rng.randint(1, 12), 1)))
                for sector in range(1, (4 if stype == "macro" else 2)):
                    for tech in (["4G", "5G"] if rng.random() < .6 else ["4G"]):
                        cells.append((f"{sid}-{sector}{tech[0]}", sid, tech, rng.choice(["n78", "n41", "B3", "B20"]) if tech == "5G" else rng.choice(["B3", "B7", "B20"]), sector, "active"))
                for etype in ("BBU", "RRU", "ROUTER"):
                    equipment.append((f"E-{sid}-{etype}", sid, etype, vendor, model if etype != "ROUTER" else "ASR-920", sites[-1][6]))
    con.execute(f"CREATE TABLE {SCHEMA}.network_site (site_id VARCHAR PRIMARY KEY, site_name VARCHAR, region VARCHAR, city VARCHAR, site_type VARCHAR, vendor VARCHAR, on_air_date DATE)")
    con.executemany(f"INSERT INTO {SCHEMA}.network_site VALUES (?,?,?,?,?,?,?)", sites)
    con.execute(f"CREATE TABLE {SCHEMA}.network_cell (cell_id VARCHAR PRIMARY KEY, site_id VARCHAR, technology VARCHAR, band VARCHAR, sector INTEGER, status VARCHAR)")
    con.executemany(f"INSERT INTO {SCHEMA}.network_cell VALUES (?,?,?,?,?,?)", cells)
    con.execute(f"CREATE TABLE {SCHEMA}.network_equipment (equipment_id VARCHAR PRIMARY KEY, site_id VARCHAR, equipment_type VARCHAR, vendor VARCHAR, model VARCHAR, install_date DATE)")
    con.executemany(f"INSERT INTO {SCHEMA}.network_equipment VALUES (?,?,?,?,?,?)", equipment)

    congested = {s[0] for s in rng.sample(sites, 6)}
    storm_region = "COAST"
    storm_day = 9   # days before today
    con.execute("CREATE TEMP TABLE cell_profile (cell_id VARCHAR, site_id VARCHAR, region VARCHAR, base_traffic DOUBLE, congested BOOLEAN)")
    con.executemany("INSERT INTO cell_profile VALUES (?,?,?,?,?)",
                    [(c[0], c[1], next(s[2] for s in sites if s[0] == c[1]), (9.0 if c[2] == "5G" else 4.5) * rng.uniform(.6, 1.4), c[1] in congested) for c in cells])
    con.execute(f"""CREATE TABLE {SCHEMA}.cell_kpi_hourly AS
        SELECT p.cell_id, TIMESTAMP '{end:%Y-%m-%d %H:%M:%S}' - INTERVAL (h) HOUR AS ts,
               ROUND(CASE WHEN p.region = '{storm_region}' AND h BETWEEN {storm_day * 24 - 18} AND {storm_day * 24} AND hash(p.cell_id) % 3 = 0 THEN 35 + hash(p.cell_id || h::VARCHAR) % 40
                          ELSE 99.2 + (hash(p.cell_id || h::VARCHAR) % 80) / 100.0 END, 2) AS availability_pct,
               ROUND(p.base_traffic * (0.35 + 0.65 * (0.5 + 0.5 * sin(((h % 24) - 6) / 24.0 * 2 * pi()))) * (CASE WHEN p.congested THEN 1.8 ELSE 1 END), 3) AS traffic_gb,
               ROUND(LEAST(99.0, (CASE WHEN p.congested THEN 78 ELSE 38 END) + 22 * sin(((h % 24) - 6) / 24.0 * 2 * pi()) + (hash(p.cell_id || 'p' || h::VARCHAR) % 900) / 100.0), 2) AS prb_utilization_pct,
               ROUND((CASE WHEN p.congested THEN 1.4 ELSE 0.35 END) + (hash(p.cell_id || 'd' || h::VARCHAR) % 30) / 100.0, 3) AS dropped_call_rate_pct,
               ROUND(GREATEST(5, (CASE WHEN p.congested THEN 60 ELSE 160 END) + (hash(p.cell_id || 't' || h::VARCHAR) % 60) - 30), 1) AS dl_throughput_mbps
        FROM cell_profile p, range(0, {days * 24}) r(h)""")

    alarms, outages, tickets = [], [], []
    a = o = t = 0
    for s in sites:
        for _ in range(rng.randint(1, 6) + (5 if s[0] in congested else 0)):
            a += 1
            typ, sev = rng.choice(ALARMS)
            raised = end - timedelta(hours=rng.randint(1, days * 24))
            cleared = None if rng.random() < .07 else raised + timedelta(minutes=rng.randint(3, 600))
            alarms.append((f"A{a:06d}", s[0], typ, sev, raised, cleared))
        if s[2] == storm_region and rng.random() < .55:
            o += 1
            start = end - timedelta(days=storm_day, hours=rng.randint(0, 6))
            dur = rng.randint(40, 900)
            outages.append((f"O{o:05d}", s[0], start, start + timedelta(minutes=dur), dur, "POWER", rng.randint(300, 9000)))
        elif rng.random() < .12:
            o += 1
            start = end - timedelta(hours=rng.randint(1, days * 24))
            dur = rng.randint(10, 240)
            outages.append((f"O{o:05d}", s[0], start, start + timedelta(minutes=dur), dur, rng.choice(["TRANSMISSION", "HARDWARE", "SOFTWARE"]), rng.randint(50, 3000)))
    for out in outages:
        t += 1
        opened = out[2] + timedelta(minutes=rng.randint(2, 30))
        res = None if rng.random() < .1 else round(rng.uniform(.5, 30), 1)
        tickets.append((f"TT{t:06d}", out[1], out[0], "P1" if out[6] > 3000 else "P2", "open" if res is None else "resolved",
                        "network_outage", opened, res))
    for _ in range(len(sites) * 2):
        t += 1
        s = rng.choice(sites)
        opened = end - timedelta(hours=rng.randint(1, days * 24))
        res = None if rng.random() < .15 else round(rng.uniform(.5, 72), 1)
        tickets.append((f"TT{t:06d}", s[0], None, rng.choice(["P3", "P4"]), "open" if res is None else "resolved",
                        rng.choice(["coverage_complaint", "slow_data", "dropped_calls", "billing_referral"]), opened, res))
    con.execute(f"CREATE TABLE {SCHEMA}.network_alarm (alarm_id VARCHAR PRIMARY KEY, site_id VARCHAR, alarm_type VARCHAR, severity VARCHAR, raised_at TIMESTAMP, cleared_at TIMESTAMP)")
    con.executemany(f"INSERT INTO {SCHEMA}.network_alarm VALUES (?,?,?,?,?,?)", alarms)
    con.execute(f"CREATE TABLE {SCHEMA}.network_outage (outage_id VARCHAR PRIMARY KEY, site_id VARCHAR, start_ts TIMESTAMP, end_ts TIMESTAMP, duration_minutes INTEGER, cause VARCHAR, customers_affected INTEGER)")
    con.executemany(f"INSERT INTO {SCHEMA}.network_outage VALUES (?,?,?,?,?,?,?)", outages)
    con.execute(f"CREATE TABLE {SCHEMA}.trouble_ticket (ticket_id VARCHAR PRIMARY KEY, site_id VARCHAR, outage_id VARCHAR, priority VARCHAR, status VARCHAR, category VARCHAR, opened_at TIMESTAMP, resolution_hours DOUBLE)")
    con.executemany(f"INSERT INTO {SCHEMA}.trouble_ticket VALUES (?,?,?,?,?,?,?,?)", tickets)
    counts = {t: con.execute(f"SELECT COUNT(*) FROM {SCHEMA}.{t}").fetchone()[0]
              for t in ("network_site", "network_cell", "network_equipment", "cell_kpi_hourly", "network_alarm", "network_outage", "trouble_ticket")}
    con.close()
    return counts


if __name__ == "__main__":
    import sys
    print(build(Path(sys.argv[1] if len(sys.argv) > 1 else "telecom.duckdb")))
