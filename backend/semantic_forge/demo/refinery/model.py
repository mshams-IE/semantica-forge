"""The Refinery Intelligence pack's curated reference model and reference questions.

This model is hand-curated and labelled ``source: curated`` so the Ask, MCP and
governance modules work in demo mode without an LLM. Running discovery on the same
tables produces Helios's own proposals for comparison.
"""
from __future__ import annotations

from semantic_forge.demo.ossie_builder import dataset, document, field, metric, relationship

MODEL_ID = "refinery"
S = "refinery"


def model_document() -> dict:
    unit = dataset("production_unit", f"{S}.production_unit", "Refinery production units (process units such as the crude distillation unit).",
                   "dimension", [
                       field("unit_id", "Production Unit", "Production unit code, e.g. CDU-1.", "String", "identifier", synonyms=("unit", "process unit")),
                       field("unit_name", "Production Unit Name", "Full name of the production unit.", "String", "dimension"),
                       field("process_area", "Process Area", "Process area the unit belongs to.", "String", "dimension"),
                       field("design_capacity_bpd", "Design Capacity", "Nameplate capacity in barrels per day.", "Integer", "measure"),
                   ], primary_key=["unit_id"], synonyms=("process unit", "plant unit"))
    floc = dataset("sap_iflot", f"{S}.sap_iflot", "SAP PM functional locations (IFLOT): where equipment is installed, by unit and system.",
                   "dimension", [
                       field("TPLNR", "Functional Location", "SAP functional location code.", "String", "identifier", synonyms=("functional location", "floc")),
                       field("PLTXT", "Functional Location Description", "Description of the functional location.", "String", "dimension"),
                       field("unit_id", "Production Unit Code", "Production unit of the functional location.", "String", "identifier"),
                       field("IWERK", "Maintenance Plant", "SAP maintenance planning plant.", "String", "dimension"),
                   ], primary_key=["TPLNR"], synonyms=("functional location",))
    equi = dataset("sap_equi", f"{S}.sap_equi", "SAP PM equipment master (EQUI): one row per physical asset.",
                   "dimension", [
                       field("EQUNR", "Equipment Number", "SAP equipment number; the verified identifier shared with PI Asset Framework (attribute SAP_EQUNR).", "String", "identifier", synonyms=("equipment id", "asset id")),
                       field("EQKTX", "Equipment", "Equipment description including its tag, e.g. Pump P-101A.", "String", "dimension", synonyms=("asset", "equipment name")),
                       field("EQART", "Equipment Type", "Object type: PUMP, COMPRESSOR, HEAT_EXCHANGER or MOTOR.", "String", "dimension", synonyms=("asset type", "equipment class")),
                       field("HERST", "Manufacturer", "Equipment manufacturer.", "String", "dimension"),
                       field("TYPBZ", "Model Number", "Manufacturer model designation.", "String", "dimension", synonyms=("model",)),
                       field("TPLNR", "Installed At", "Functional location where the equipment is installed.", "String", "identifier"),
                       field("ABCKZ", "Criticality", "ABC criticality: A = critical, B = important, C = other.", "String", "dimension", synonyms=("criticality class", "critical equipment")),
                       field("INBDT", "Installation Date", "Date the equipment entered service.", "Date", "time"),
                       field("STATUS", "Equipment Status", "System status of the equipment record.", "String", "dimension"),
                   ], primary_key=["EQUNR"], synonyms=("equipment", "asset"))
    aufk = dataset("sap_aufk", f"{S}.sap_aufk", "SAP PM maintenance orders (AUFK): corrective (PM01), preventive (PM02) and inspection (PM03) work.",
                   "fact", [
                       field("AUFNR", "Work Order", "Maintenance order number.", "String", "identifier", synonyms=("order", "work order number")),
                       field("EQUNR", "Equipment Number", "Equipment the order is for.", "String", "identifier"),
                       field("AUART", "Order Type", "PM01 corrective, PM02 preventive, PM03 inspection.", "String", "dimension", synonyms=("work order type",)),
                       field("PRIOK", "Priority", "1 = very high to 4 = low.", "String", "dimension"),
                       field("STATUS", "Order Status", "CRTD created, REL released (both open); TECO technically complete, CLSD closed.", "String", "dimension"),
                       field("ERDAT", "Created On", "Date the order was created.", "Date", "time"),
                       field("GLTRP", "Planned Finish", "Basic finish date planned for the order.", "Date", "time", synonyms=("due date",)),
                       field("GETRI", "Actual Finish", "Date the work was actually finished.", "Date", "time"),
                       field("DAMAGE_CODE", "Failure Mode", "Damage code recorded on corrective orders.", "String", "dimension", synonyms=("damage code", "failure pattern")),
                       field("COST", "Order Cost", "Actual cost of the order in EUR.", "Decimal", "measure"),
                   ], primary_key=["AUFNR"], synonyms=("maintenance order", "work order"))
    reading = dataset("v_equipment_reading", f"{S}.v_equipment_reading",
                      "Curated view: hourly PI System readings joined to their PI attribute, the SAP equipment (via the PI AF attribute SAP_EQUNR) and the approved engineering limits. Excludes readings with quality Bad.",
                      "fact", [
                          field("tag", "PI Tag", "PI point name.", "String", "identifier"),
                          field("ts", "Reading Time", "Timestamp of the hourly reading.", "DateTime", "time"),
                          field("reading_date", "Reading Date", "Calendar date of the reading.", "Date", "time"),
                          field("value", "Reading Value", "Measured value, in the unit of measure.", "Float", "measure"),
                          field("quality", "Reading Quality", "PI quality: Good or Questionable (Bad readings are excluded).", "String", "dimension"),
                          field("attribute", "Measured Attribute", "bearing_temperature, winding_temperature, outlet_temperature, vibration or discharge_pressure.", "String", "dimension", synonyms=("sensor", "measurement type")),
                          field("uom", "Unit of Measure", "Engineering unit: degC, mm/s or bar.", "String", "dimension"),
                          field("equnr", "Equipment Number", "SAP equipment number from PI AF.", "String", "identifier"),
                          field("high_limit", "High Limit", "Approved high alarm limit for this equipment and attribute.", "Float", "measure"),
                          field("above_high", "Above High Limit", "1 when the reading exceeds the approved high limit.", "Integer", "measure"),
                          field("above_high_high", "Above High-High Limit", "1 when the reading exceeds the approved high-high limit.", "Integer", "measure"),
                      ], synonyms=("sensor reading", "process data", "time series"))
    rels = [
        relationship("sap_aufk", ["EQUNR"], "sap_equi", ["EQUNR"]),
        relationship("v_equipment_reading", ["equnr"], "sap_equi", ["EQUNR"], match_ratio=0.97),
        relationship("sap_equi", ["TPLNR"], "sap_iflot", ["TPLNR"]),
        relationship("sap_iflot", ["unit_id"], "production_unit", ["unit_id"]),
    ]
    wo = f"{S}.sap_aufk"
    rd = f"{S}.v_equipment_reading"
    open_ = "sap_aufk.STATUS IN ('CRTD', 'REL')"
    metrics = [
        metric("work_order_count", "COUNT(sap_aufk.AUFNR)", "Number of maintenance orders.", wo, datatype="Integer"),
        metric("open_work_order_count", f"SUM(CASE WHEN {open_} THEN 1 ELSE 0 END)", "Orders not yet technically complete (status CRTD or REL).", wo, datatype="Integer", synonyms=("backlog",)),
        metric("overdue_work_order_count", f"SUM(CASE WHEN {open_} AND sap_aufk.GLTRP < CURRENT_DATE THEN 1 ELSE 0 END)",
               "Open orders whose planned finish date has passed.", wo, datatype="Integer", synonyms=("overdue maintenance",), critical=True),
        metric("corrective_work_order_count", "SUM(CASE WHEN sap_aufk.AUART = 'PM01' THEN 1 ELSE 0 END)", "Corrective (breakdown) maintenance orders, PM01.", wo, datatype="Integer", synonyms=("failures", "breakdowns")),
        metric("maintenance_cost", "SUM(sap_aufk.COST)", "Total actual maintenance cost in EUR.", wo),
        metric("corrective_maintenance_cost", "SUM(CASE WHEN sap_aufk.AUART = 'PM01' THEN sap_aufk.COST ELSE 0 END)", "Actual cost of corrective orders in EUR.", wo),
        metric("reading_count", "COUNT(v_equipment_reading.value)", "Number of usable hourly readings.", rd, datatype="Integer"),
        metric("max_reading", "MAX(v_equipment_reading.value)", "Highest reading. Filter by Measured Attribute: values of different attributes have different units.", rd, datatype="Float"),
        metric("avg_reading", "AVG(v_equipment_reading.value)", "Average reading. Filter by Measured Attribute: values of different attributes have different units.", rd, datatype="Float"),
        metric("readings_above_high_limit", "SUM(v_equipment_reading.above_high)", "Hourly readings above the approved high limit.", rd, datatype="Integer",
               synonyms=("threshold exceedances", "excursions", "above threshold"), critical=True),
        metric("readings_above_high_high_limit", "SUM(v_equipment_reading.above_high_high)", "Hourly readings above the approved high-high limit.", rd, datatype="Integer", critical=True),
    ]
    return document(MODEL_ID, "Refinery Intelligence (demo): SAP PM equipment, functional locations and maintenance orders, with PI System readings and approved engineering limits. Synthetic data.",
                    [unit, floc, equi, aufk, reading], rels, metrics,
                    "Curated demonstration model. Equipment is matched between SAP and PI only through the verified identifier EQUNR. Thresholds are illustrative; never infer operating or safety recommendations from them.")


def reference_suite() -> dict:
    q = []

    def add(qid: str, question: str, sql: str, grounding: list[str]) -> None:
        q.append({"id": qid, "question": question, "reference_sql": sql,
                  "minimum_tools": ["search_semantics", "run_query"], "grounding": grounding})

    add("R01", "Which pumps had bearing temperature readings above their approved high limit in the last 7 days?",
        f"SELECT e.EQKTX, SUM(r.above_high) AS readings_above_high_limit FROM {S}.v_equipment_reading r JOIN {S}.sap_equi e ON r.equnr = e.EQUNR "
        "WHERE e.EQART = 'PUMP' AND r.attribute = 'bearing_temperature' AND r.ts >= CURRENT_DATE - INTERVAL 7 DAY GROUP BY e.EQKTX HAVING SUM(r.above_high) > 0",
        ["readings_above_high_limit"])
    add("R02", "How many overdue work orders does each criticality class have?",
        f"SELECT e.ABCKZ, SUM(CASE WHEN w.STATUS IN ('CRTD','REL') AND w.GLTRP < CURRENT_DATE THEN 1 ELSE 0 END) AS overdue_work_order_count "
        f"FROM {S}.sap_aufk w JOIN {S}.sap_equi e ON w.EQUNR = e.EQUNR GROUP BY e.ABCKZ", ["overdue_work_order_count"])
    add("R03", "Which production units have the most readings above high limits?",
        f"SELECT u.unit_name, SUM(r.above_high) AS readings_above_high_limit FROM {S}.v_equipment_reading r JOIN {S}.sap_equi e ON r.equnr = e.EQUNR "
        f"JOIN {S}.sap_iflot f ON e.TPLNR = f.TPLNR JOIN {S}.production_unit u ON f.unit_id = u.unit_id GROUP BY u.unit_name",
        ["readings_above_high_limit"])
    add("R04", "What are the most common failure modes on pumps?",
        f"SELECT w.DAMAGE_CODE, SUM(CASE WHEN w.AUART = 'PM01' THEN 1 ELSE 0 END) AS corrective_work_order_count FROM {S}.sap_aufk w "
        f"JOIN {S}.sap_equi e ON w.EQUNR = e.EQUNR WHERE e.EQART = 'PUMP' GROUP BY w.DAMAGE_CODE", ["corrective_work_order_count"])
    add("R05", "What was the corrective maintenance cost by equipment type?",
        f"SELECT e.EQART, SUM(CASE WHEN w.AUART = 'PM01' THEN w.COST ELSE 0 END) AS corrective_maintenance_cost FROM {S}.sap_aufk w "
        f"JOIN {S}.sap_equi e ON w.EQUNR = e.EQUNR GROUP BY e.EQART", ["corrective_maintenance_cost"])
    return {"id": "refinery-demo", "version": "1.0.0", "model_id": MODEL_ID,
            "description": "Reference questions for the Refinery Intelligence demo pack.", "questions": q}
