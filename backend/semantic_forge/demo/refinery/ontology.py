"""Refinery Intelligence: a LinkML domain extension and its Helios source mapping."""
from __future__ import annotations

EXTENSION = """\
id: https://w3id.org/semantic-forge/ontology/packs/refinery
name: refinery
title: Refinery asset and maintenance ontology
description: Equipment, locations, sensor signals, maintenance work and approved limits in a refinery.
version: 1.0.0
license: Apache-2.0
prefixes:
  linkml: https://w3id.org/linkml/
  sfc: https://w3id.org/semantic-forge/ontology/core/
  rf: https://w3id.org/semantic-forge/ontology/packs/refinery/
default_prefix: rf
default_range: string
imports:
  - linkml:types
  - sf_core
classes:
  Site:
    is_a: EnterpriseEntity
    description: A refinery site or plant (SAP maintenance plant).
  ProductionUnit:
    is_a: EnterpriseEntity
    description: A process unit such as a crude distillation unit or a catalytic cracker.
    attributes:
      process_area: {}
      design_capacity_bpd: {range: integer}
      site: {range: Site}
  FunctionalLocation:
    is_a: EnterpriseEntity
    description: A place in the plant hierarchy where equipment is installed (SAP functional location).
    attributes:
      unit: {range: ProductionUnit}
  Equipment:
    is_a: EnterpriseEntity
    description: A maintainable physical item (SAP equipment master).
    attributes:
      tag: {description: Plant tag such as P-104A.}
      equipment_type: {range: EquipmentType}
      manufacturer: {}
      model_number: {}
      criticality: {range: Criticality}
      installed_at: {range: FunctionalLocation}
  Pump: {is_a: Equipment, description: A centrifugal or positive-displacement pump.}
  Compressor: {is_a: Equipment}
  HeatExchanger: {is_a: Equipment}
  ElectricMotor: {is_a: Equipment}
  MeasurementPoint:
    is_a: InformationAsset
    description: A historian tag that measures one attribute of one piece of equipment (PI point).
    attributes:
      measures: {range: Equipment}
      measured_attribute: {}
      unit_of_measure: {}
  SensorReading:
    is_a: Event
    description: One historian value for a measurement point.
    attributes:
      point: {range: MeasurementPoint}
      value: {range: float}
      quality: {range: ReadingQuality}
  MaintenanceWorkOrder:
    is_a: Event
    description: Planned or corrective maintenance work on equipment (SAP PM order).
    attributes:
      equipment: {range: Equipment}
      order_type: {}
      priority: {}
      status: {range: WorkOrderStatus}
      failure_mode: {range: FailureMode}
      cost: {range: decimal}
  FailureMode:
    is_a: SemanticConcept
    description: How equipment fails (bearing, seal leak, cavitation and so on).
  OperatingLimit:
    is_a: SemanticConcept
    description: An approved engineering limit for one attribute of one piece of equipment.
    attributes:
      limited_equipment: {range: Equipment}
      high_limit: {range: float}
      high_high_limit: {range: float}
      approved_by: {range: EngineeringDocument}
  EngineeringDocument:
    is_a: InformationAsset
    description: A manual, procedure or specification for an equipment model.
    attributes:
      doc_type: {}
      applies_to_model: {}
  WorkOrderOnEquipment: {is_a: Relationship, description: A work order is raised against equipment.}
  ReadingOfEquipment: {is_a: Relationship, description: A sensor reading measures equipment.}
  InstalledAt: {is_a: Relationship, description: Equipment is installed at a functional location.}
  LocatedInUnit: {is_a: Relationship, description: A functional location belongs to a production unit.}
enums:
  Criticality:
    permissible_values:
      A: {description: Safety or production critical}
      B: {description: Important}
      C: {description: Run to failure acceptable}
  EquipmentType:
    permissible_values: {PUMP: {}, COMPRESSOR: {}, HEAT_EXCHANGER: {}, MOTOR: {}}
  WorkOrderStatus:
    permissible_values: {CRTD: {description: Created}, REL: {description: Released}, TECO: {description: Technically complete}}
  ReadingQuality:
    permissible_values: {Good: {}, Questionable: {}, Bad: {}}
"""

MAPPING = """\
model: refinery
ontology_version: refinery@1.0.0
database: refinery
entities:
  - ossie_element: production_unit
    class: ProductionUnit
    identifiers: {primary: [unit_id], display: [unit_name]}
    attributes:
      - {attribute: process_area, columns: [process_area]}
      - {attribute: design_capacity_bpd, columns: [design_capacity_bpd]}
  - ossie_element: sap_iflot
    class: FunctionalLocation
    identifiers: {primary: [TPLNR], display: [PLTXT]}
  - ossie_element: sap_equi
    class: Equipment
    identifiers: {primary: [EQUNR], display: [EQKTX], aliases: [EQKTX], alias_templates: ["{HERST} {TYPBZ}"]}
    attributes:
      - {attribute: equipment_type, columns: [EQART]}
      - {attribute: manufacturer, columns: [HERST]}
      - {attribute: model_number, columns: [TYPBZ]}
      - {attribute: criticality, columns: [ABCKZ]}
  - ossie_element: sap_aufk
    class: MaintenanceWorkOrder
    identifiers: {primary: [AUFNR]}
    attributes:
      - {attribute: order_type, columns: [AUART]}
      - {attribute: priority, columns: [PRIOK]}
      - {attribute: status, columns: [STATUS]}
      - {attribute: failure_mode, columns: [DAMAGE_CODE]}
      - {attribute: cost, columns: [COST]}
  - ossie_element: v_equipment_reading
    class: SensorReading
    identifiers: {primary: [tag, ts]}
    attributes:
      - {attribute: value, columns: [value]}
      - {attribute: quality, columns: [quality]}
relationships:
  - {ossie_relationship: sap_aufk__equnr__sap_equi, edge: WorkOrderOnEquipment}
  - {ossie_relationship: v_equipment_reading__equnr__sap_equi, edge: ReadingOfEquipment}
  - {ossie_relationship: sap_equi__tplnr__sap_iflot, edge: InstalledAt}
  - {ossie_relationship: sap_iflot__unit_id__production_unit, edge: LocatedInUnit}
concepts:
  - {glossary_term: Overdue work order, class: MaintenanceWorkOrder, ossie_element: metrics.overdue_work_order_count}
  - {glossary_term: Limit exceedance, class: OperatingLimit, ossie_element: metrics.readings_above_high_limit}
"""
