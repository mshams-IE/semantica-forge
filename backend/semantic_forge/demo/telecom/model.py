"""The Network Intelligence pack's curated reference model and reference questions."""
from __future__ import annotations

from semantic_forge.demo.ossie_builder import dataset, document, field, metric, relationship

MODEL_ID = "telecom"
S = "telecom"


def model_document() -> dict:
    site = dataset("network_site", f"{S}.network_site", "Radio network sites: where the base stations are.", "dimension", [
        field("site_id", "Site", "Site identifier, e.g. S0012.", "String", "identifier", synonyms=("site", "base station", "tower")),
        field("site_name", "Site Name", "Human-readable site name.", "String", "dimension"),
        field("region", "Region", "Operating region: NORTH, CENTRAL, SOUTH or COAST.", "String", "dimension", synonyms=("area",)),
        field("city", "City", "City the site serves.", "String", "dimension"),
        field("site_type", "Site Type", "macro or small_cell.", "String", "dimension"),
        field("vendor", "RAN Vendor", "Radio equipment vendor at the site.", "String", "dimension", synonyms=("vendor",)),
        field("on_air_date", "On-Air Date", "Date the site went live.", "Date", "time"),
    ], primary_key=["site_id"], synonyms=("site", "cell site"))
    cell = dataset("network_cell", f"{S}.network_cell", "Radio cells (sectors per technology) on each site.", "dimension", [
        field("cell_id", "Cell", "Cell identifier: site, sector and technology.", "String", "identifier", synonyms=("cell", "sector")),
        field("site_id", "Site", "Site the cell belongs to.", "String", "identifier"),
        field("technology", "Technology", "4G or 5G.", "String", "dimension", synonyms=("RAT", "generation")),
        field("band", "Band", "Frequency band.", "String", "dimension"),
        field("sector", "Sector", "Sector number on the site.", "Integer", "dimension"),
        field("status", "Cell Status", "Administrative status.", "String", "dimension"),
    ], primary_key=["cell_id"], synonyms=("cell",))
    kpi = dataset("cell_kpi_hourly", f"{S}.cell_kpi_hourly", "Hourly performance counters per cell (PM data).", "fact", [
        field("cell_id", "Cell", "Cell the counters are for.", "String", "identifier"),
        field("ts", "Hour", "Start of the hour.", "DateTime", "time"),
        field("availability_pct", "Availability %", "Share of the hour the cell was in service.", "Float", "measure"),
        field("traffic_gb", "Traffic (GB)", "Data volume carried in the hour, gigabytes.", "Float", "measure", synonyms=("data volume",)),
        field("prb_utilization_pct", "PRB Utilization %", "Physical resource block utilization: radio capacity used.", "Float", "measure", synonyms=("load", "congestion")),
        field("dropped_call_rate_pct", "Dropped Call Rate %", "Calls dropped as a share of calls.", "Float", "measure", synonyms=("DCR",)),
        field("dl_throughput_mbps", "DL Throughput (Mbps)", "Average downlink user throughput.", "Float", "measure", synonyms=("speed",)),
    ], synonyms=("performance counters", "KPIs"))
    alarm = dataset("network_alarm", f"{S}.network_alarm", "Network alarms raised by site equipment.", "fact", [
        field("alarm_id", "Alarm", "Alarm identifier.", "String", "identifier"),
        field("site_id", "Site", "Site that raised the alarm.", "String", "identifier"),
        field("alarm_type", "Alarm Type", "LINK_DOWN, POWER_FAIL, HIGH_TEMP, VSWR, SYNC_LOSS or FAN_FAIL.", "String", "dimension"),
        field("severity", "Severity", "critical, major or minor.", "String", "dimension"),
        field("raised_at", "Raised At", "When the alarm was raised.", "DateTime", "time"),
        field("cleared_at", "Cleared At", "When the alarm cleared; empty while active.", "DateTime", "time"),
    ], primary_key=["alarm_id"], synonyms=("alarms", "faults"))
    outage = dataset("network_outage", f"{S}.network_outage", "Service outages at sites, with customer impact.", "fact", [
        field("outage_id", "Outage", "Outage identifier.", "String", "identifier"),
        field("site_id", "Site", "Affected site.", "String", "identifier"),
        field("start_ts", "Outage Start", "When service was lost.", "DateTime", "time"),
        field("end_ts", "Outage End", "When service was restored.", "DateTime", "time"),
        field("duration_minutes", "Duration (min)", "Outage duration in minutes.", "Integer", "measure"),
        field("cause", "Cause", "POWER, TRANSMISSION, HARDWARE or SOFTWARE.", "String", "dimension", synonyms=("root cause",)),
        field("customers_affected", "Customers Affected", "Customers without service during the outage.", "Integer", "measure", synonyms=("customer impact",)),
    ], primary_key=["outage_id"], synonyms=("outages", "incidents"))
    ticket = dataset("trouble_ticket", f"{S}.trouble_ticket", "Trouble tickets from operations and customer care.", "fact", [
        field("ticket_id", "Ticket", "Ticket identifier.", "String", "identifier"),
        field("site_id", "Site", "Site the ticket concerns.", "String", "identifier"),
        field("outage_id", "Outage", "Related outage, when there is one.", "String", "identifier"),
        field("priority", "Priority", "P1 (highest) to P4.", "String", "dimension"),
        field("status", "Ticket Status", "open or resolved.", "String", "dimension"),
        field("category", "Category", "network_outage, coverage_complaint, slow_data, dropped_calls or billing_referral.", "String", "dimension"),
        field("opened_at", "Opened At", "When the ticket was opened.", "DateTime", "time"),
        field("resolution_hours", "Resolution Time (h)", "Hours from opening to resolution; empty while open.", "Float", "measure"),
    ], primary_key=["ticket_id"], synonyms=("tickets", "trouble tickets"))
    rels = [
        relationship("network_cell", ["site_id"], "network_site", ["site_id"]),
        relationship("cell_kpi_hourly", ["cell_id"], "network_cell", ["cell_id"]),
        relationship("network_alarm", ["site_id"], "network_site", ["site_id"]),
        relationship("network_outage", ["site_id"], "network_site", ["site_id"]),
        relationship("trouble_ticket", ["site_id"], "network_site", ["site_id"]),
    ]
    k, a, o, t = f"{S}.cell_kpi_hourly", f"{S}.network_alarm", f"{S}.network_outage", f"{S}.trouble_ticket"
    metrics = [
        metric("cell_availability_pct", "AVG(cell_kpi_hourly.availability_pct)", "Average hourly cell availability, percent.", k, datatype="Float", critical=True, synonyms=("availability", "uptime")),
        metric("traffic_tb", "SUM(cell_kpi_hourly.traffic_gb) / 1024", "Data traffic carried, terabytes.", k, datatype="Float", synonyms=("traffic", "data volume")),
        metric("avg_prb_utilization_pct", "AVG(cell_kpi_hourly.prb_utilization_pct)", "Average radio capacity used; above about 70% means congestion.", k, datatype="Float", synonyms=("congestion", "load")),
        metric("congested_hours", "SUM(CASE WHEN cell_kpi_hourly.prb_utilization_pct > 80 THEN 1 ELSE 0 END)", "Cell-hours with PRB utilization above 80%.", k, datatype="Integer", critical=True),
        metric("dropped_call_rate_pct", "AVG(cell_kpi_hourly.dropped_call_rate_pct)", "Average dropped-call rate, percent.", k, datatype="Float", critical=True, synonyms=("DCR",)),
        metric("avg_dl_throughput_mbps", "AVG(cell_kpi_hourly.dl_throughput_mbps)", "Average downlink throughput, Mbps.", k, datatype="Float"),
        metric("alarm_count", "COUNT(network_alarm.alarm_id)", "Alarms raised.", a, datatype="Integer"),
        metric("critical_alarm_count", "SUM(CASE WHEN network_alarm.severity = 'critical' THEN 1 ELSE 0 END)", "Critical alarms raised.", a, datatype="Integer", critical=True),
        metric("active_alarm_count", "SUM(CASE WHEN network_alarm.cleared_at IS NULL THEN 1 ELSE 0 END)", "Alarms not yet cleared.", a, datatype="Integer"),
        metric("outage_count", "COUNT(network_outage.outage_id)", "Number of outages.", o, datatype="Integer"),
        metric("outage_minutes", "SUM(network_outage.duration_minutes)", "Total outage minutes.", o, datatype="Integer"),
        metric("customers_affected", "SUM(network_outage.customers_affected)", "Customers who lost service (summed over outages).", o, datatype="Integer", critical=True),
        metric("ticket_count", "COUNT(trouble_ticket.ticket_id)", "Trouble tickets opened.", t, datatype="Integer"),
        metric("open_ticket_count", "SUM(CASE WHEN trouble_ticket.status = 'open' THEN 1 ELSE 0 END)", "Tickets still open.", t, datatype="Integer"),
        metric("mttr_hours", "AVG(trouble_ticket.resolution_hours)", "Mean time to resolve tickets, hours (resolved tickets only).", t, datatype="Float", critical=True, synonyms=("MTTR",)),
    ]
    return document(MODEL_ID, "Network Intelligence (demo): radio sites and cells, hourly performance counters, alarms, outages and trouble tickets. Synthetic data.",
                    [site, cell, kpi, alarm, outage, ticket], rels, metrics,
                    "Curated demonstration model of a mobile network. Availability and KPI thresholds are illustrative.")


def reference_suite() -> dict:
    q = []

    def add(qid: str, question: str, sql: str, grounding: list[str]) -> None:
        q.append({"id": qid, "question": question, "reference_sql": sql, "minimum_tools": ["search_semantics", "run_query"], "grounding": grounding})

    add("T01", "Which regions had the lowest cell availability?",
        f"SELECT s.region, AVG(k.availability_pct) AS cell_availability_pct FROM {S}.cell_kpi_hourly k JOIN {S}.network_cell c ON k.cell_id = c.cell_id "
        f"JOIN {S}.network_site s ON c.site_id = s.site_id GROUP BY s.region", ["cell_availability_pct"])
    add("T02", "Which sites have the most congested hours?",
        f"SELECT s.site_id, SUM(CASE WHEN k.prb_utilization_pct > 80 THEN 1 ELSE 0 END) AS congested_hours FROM {S}.cell_kpi_hourly k "
        f"JOIN {S}.network_cell c ON k.cell_id = c.cell_id JOIN {S}.network_site s ON c.site_id = s.site_id GROUP BY s.site_id", ["congested_hours"])
    add("T03", "How many customers were affected by outages, by cause?",
        f"SELECT cause, SUM(customers_affected) AS customers_affected FROM {S}.network_outage GROUP BY cause", ["customers_affected"])
    add("T04", "What is the mean time to resolve tickets by priority?",
        f"SELECT priority, AVG(resolution_hours) AS mttr_hours FROM {S}.trouble_ticket GROUP BY priority", ["mttr_hours"])
    add("T05", "How many critical alarms did each RAN vendor raise?",
        f"SELECT s.vendor, SUM(CASE WHEN a.severity = 'critical' THEN 1 ELSE 0 END) AS critical_alarm_count FROM {S}.network_alarm a "
        f"JOIN {S}.network_site s ON a.site_id = s.site_id GROUP BY s.vendor", ["critical_alarm_count"])
    return {"id": "telecom-demo", "version": "1.0.0", "model_id": MODEL_ID, "description": "Reference questions for the Network Intelligence demo pack.", "questions": q}
