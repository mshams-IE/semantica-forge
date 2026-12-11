"""Ontology studio: versioned LinkML domain extensions with Helios source mappings.

Parsing and mapping validation use Helios's own ontology parser (``helios_cortex.ontology``),
so what the studio shows is what Helios reads. The instance knowledge graph (Helios's graph
gateway) is not part of Helios 0.3.0 and is shown as roadmap only.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import secrets
import shutil
import tempfile
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import desc, select

from semantic_forge.db import OntologyVersion, utcnow
from semantic_forge.security.identity import Identity, Role

CORE = Path(__file__).resolve().parent.parent / "ontology_core" / "sf_core.yaml"
ALLOWED_IMPORTS = {"linkml:types", "sf_core"}
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
_CLASS = re.compile(r"^[A-Z][A-Za-z0-9]{1,63}$")
KIND_PARENT = {"entity": "EnterpriseEntity", "event": "Event", "asset": "InformationAsset", "concept": "SemanticConcept"}


class OntologyError(Exception):
    pass


def _bump(version: str) -> str:
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)$", version or "")
    return f"{m[1]}.{int(m[2]) + 1}.0" if m else "1.0.0"


def _camel(name: str) -> str:
    words = re.split(r"[^A-Za-z0-9]+", re.sub(r"^(v|dim|fact|fct|sap|pi|tbl)_", "", name.lower()))
    out = "".join(w[:1].upper() + w[1:] for w in words if w)
    return out if out[:1].isalpha() else "C" + out


class OntologyService:
    def __init__(self, svc):  # noqa: ANN001
        self.svc = svc

    # ------------------------------------------------------------------ parsing
    def parse(self, schema_yaml: str, mapping_yaml: str | None, model_id: str | None) -> dict[str, Any]:
        """Parse with Helios; return the graph plus every problem a person can act on."""
        from helios_cortex.ontology.mapping import SourceMapping, mapping_problems
        from helios_cortex.ontology.parser import parse

        problems: list[str] = []
        try:
            doc = yaml.safe_load(schema_yaml)
        except yaml.YAMLError as exc:
            return {"ok": False, "problems": [f"schema is not valid YAML: {str(exc).splitlines()[0]}"]}
        if not isinstance(doc, dict) or not _NAME.match(str(doc.get("name", ""))):
            return {"ok": False, "problems": ["schema needs a plain name (letters, digits, underscore)"]}
        bad = [i for i in doc.get("imports") or [] if i not in ALLOWED_IMPORTS]
        if bad:
            # SchemaView would fetch URLs or read local files for other imports: refuse them.
            return {"ok": False, "problems": [f"imports {bad} are not allowed; use linkml:types and sf_core"]}
        mapping = None
        if mapping_yaml:
            try:
                mapping = SourceMapping.model_validate(yaml.safe_load(mapping_yaml))
            except Exception as exc:  # noqa: BLE001 - pydantic or YAML: report, don't crash
                problems.append(f"mapping is not a valid Helios source mapping: {str(exc).splitlines()[0]}")
        model = self._model_doc(model_id) if model_id else None
        if model_id and model is None:
            problems.append(f"semantic model {model_id!r} is not published, so mapped tables cannot be checked")
        tmp = Path(tempfile.mkdtemp(prefix="sf-onto-"))
        try:
            shutil.copy(CORE, tmp / "sf_core.yaml")
            root = tmp / f"{doc['name']}.yaml"
            root.write_text(schema_yaml)
            try:
                result = parse(str(root), str(doc.get("version") or "0.1.0"), ossie_model=model, mappings=[mapping] if mapping else [])
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "problems": problems + [f"Helios could not parse the schema: {type(exc).__name__}: {str(exc)[:300]}"]}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        graph = result.graph
        classes = {n.key for n in graph.nodes if n.label == "Class"}
        if mapping:
            problems += mapping_problems(mapping, model, classes)
        problems += [f"broken mapping: {b}" for b in result.broken_mappings]
        return {"ok": not problems, "problems": problems, "graph": graph, "content_hash": graph.content_hash, "doc": doc, "mapping": mapping}

    def _model_doc(self, model_id: str) -> dict | None:
        from semantic_forge.services import registry
        try:
            return json.loads(registry.document(self.svc, model_id, None, "json"))
        except Exception:  # noqa: BLE001
            return None

    # ------------------------------------------------------------------ views
    @staticmethod
    def view(graph, mapping, model: dict | None) -> dict[str, Any]:  # noqa: ANN001
        """A UI-friendly shape: classes with own attributes, taxonomy, class links, enums, mappings."""
        classes, attrs, enums = {}, {}, {}
        for n in graph.nodes:
            if n.label == "Class":
                classes[n.key] = {"name": n.key, **n.properties, "parent": None, "attributes": [], "mapped_to": None}
            elif n.label == "Attribute" and not n.properties.get("inherited"):
                attrs[n.key] = n.properties
            elif n.label == "Enum":
                enums[n.key] = []
        for e in graph.edges:
            if e.type == "IS_A" and e.from_key in classes:
                classes[e.from_key]["parent"] = e.to_key
            elif e.type == "MATERIALISES_AS" and e.from_label == "Enum":
                enums.setdefault(e.from_key, []).append(e.to_key.split("#", 1)[1])
        links = []
        for key, p in attrs.items():
            cls = key.split("#", 1)[0]
            if cls in classes:
                classes[cls]["attributes"].append({"name": p["slot_name"], "range": p.get("range") or "string",
                                                   "identifier": p.get("identifier", False), "multivalued": p.get("multivalued", False)})
                if p.get("range") in classes:
                    links.append({"from": cls, "to": p["range"], "via": p["slot_name"]})
        mappings = []
        tables = {d["name"]: d.get("source") or d.get("table") for d in (model or {}).get("datasets", [])}
        if mapping:
            for ent in mapping.entities:
                if ent.class_name in classes:
                    classes[ent.class_name]["mapped_to"] = ent.ossie_element
                mappings.append({"class": ent.class_name, "dataset": ent.ossie_element, "table": tables.get(ent.ossie_element),
                                 "primary": list(ent.identifiers.primary), "display": list(ent.identifiers.display),
                                 "aliases": list(ent.identifiers.aliases), "alias_templates": list(ent.identifiers.alias_templates),
                                 "attributes": [{"attribute": a.attribute, "columns": list(a.columns)} for a in ent.attributes]})
        rels = [{"relationship": r.ossie_relationship, "edge": r.edge} for r in (mapping.relationships if mapping else [])]
        concepts = [{"term": c.glossary_term, "class": c.class_name, "element": c.ossie_element} for c in (mapping.concepts if mapping else [])]
        kinds: dict[str, int] = {}
        for c in classes.values():
            kinds[c["kind"]] = kinds.get(c["kind"], 0) + 1
        return {"classes": list(classes.values()), "links": links, "enums": [{"name": k, "values": v} for k, v in enums.items()],
                "mappings": mappings, "relationships": rels, "concepts": concepts,
                "stats": {"classes": len(classes), "attributes": len(attrs), "enums": len(enums), "mapped": len(mappings),
                          "kinds": kinds, "nodes": len(graph.nodes), "edges": len(graph.edges)}}

    # ------------------------------------------------------------------ versions
    def list(self) -> list[dict]:
        with self.svc.db.session() as s:
            rows = list(s.scalars(select(OntologyVersion).order_by(OntologyVersion.ontology, desc(OntologyVersion.created_at))))
            return [self._summary(r) for r in rows]

    @staticmethod
    def _summary(r: OntologyVersion) -> dict:
        return {"id": r.id, "ontology": r.ontology, "version": r.version, "model_id": r.model_id, "status": r.status, "source": r.source,
                "notes": r.notes, "sha256": r.sha256, "created_by": r.created_by, "created_at": r.created_at.isoformat(),
                "published_by": r.published_by, "published_at": r.published_at.isoformat() if r.published_at else None}

    def get(self, vid: str) -> dict:
        with self.svc.db.session() as s:
            r = s.get(OntologyVersion, vid)
            if r is None:
                raise OntologyError("no such ontology version")
            out = self._summary(r) | {"schema_yaml": r.schema_yaml, "mapping_yaml": r.mapping_yaml}
        parsed = self.parse(out["schema_yaml"], out["mapping_yaml"], out["model_id"])
        out["problems"] = parsed["problems"]
        if "graph" in parsed:
            out["content_hash"] = parsed["content_hash"]
            out["view"] = self.view(parsed["graph"], parsed.get("mapping"), self._model_doc(out["model_id"]) if out["model_id"] else None)
        return out

    def active(self, ontology: str | None = None, model_id: str | None = None) -> dict | None:
        with self.svc.db.session() as s:
            q = select(OntologyVersion).where(OntologyVersion.status == "published").order_by(desc(OntologyVersion.published_at))
            if ontology:
                q = q.where(OntologyVersion.ontology == ontology)
            if model_id:
                q = q.where(OntologyVersion.model_id == model_id)
            r = s.scalars(q.limit(1)).first()
            return self._summary(r) | {"schema_yaml": r.schema_yaml, "mapping_yaml": r.mapping_yaml} if r else None

    def create(self, ident: Identity, *, schema_yaml: str, mapping_yaml: str | None, model_id: str | None,
               notes: str = "", source: str = "editor") -> dict:
        if not ident.has(Role.MODELER):
            raise PermissionError("creating ontology versions needs the modeler role")
        try:
            doc = yaml.safe_load(schema_yaml)
        except yaml.YAMLError as exc:
            raise OntologyError(f"schema is not valid YAML: {str(exc).splitlines()[0]}") from None
        if not isinstance(doc, dict) or not _NAME.match(str(doc.get("name", ""))):
            raise OntologyError("schema needs a plain name (letters, digits, underscore)")
        name = doc["name"]
        with self.svc.db.session() as s:
            latest = s.scalars(select(OntologyVersion).where(OntologyVersion.ontology == name)
                               .order_by(desc(OntologyVersion.created_at)).limit(1)).first()
            latest_version = latest.version if latest else None
        version = str(doc.get("version") or "")
        if not re.match(r"^\d+\.\d+\.\d+$", version) or (latest_version and version == latest_version):
            version = _bump(latest_version) if latest_version else "1.0.0"
        if doc.get("version") != version:
            doc["version"] = version
            schema_yaml = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)
        if mapping_yaml:
            m = yaml.safe_load(mapping_yaml)
            if isinstance(m, dict) and m.get("ontology_version") != f"{name}@{version}":
                m["ontology_version"] = f"{name}@{version}"      # the mapping always targets this version
                mapping_yaml = yaml.safe_dump(m, sort_keys=False, allow_unicode=True)
        parsed = self.parse(schema_yaml, mapping_yaml, model_id)
        if "graph" not in parsed:
            raise OntologyError("; ".join(parsed["problems"]))
        with self.svc.db.session() as s:
            sha = hashlib.sha256((schema_yaml + "\n---\n" + (mapping_yaml or "")).encode()).hexdigest()
            vid = f"onto-{secrets.token_hex(6)}"
            s.add(OntologyVersion(id=vid, ontology=name, version=version, model_id=model_id, schema_yaml=schema_yaml,
                                  mapping_yaml=mapping_yaml, sha256=sha, status="draft", source=source, notes=notes,
                                  created_by=ident.username))
        self.svc.audit.record(ident.username, "ontology.version.created", target=vid,
                              details={"ontology": name, "version": version, "source": source, "problems": len(parsed["problems"])})
        return self.get(vid)

    def publish(self, ident: Identity, vid: str) -> dict:
        if not ident.has(Role.REVIEWER):
            raise PermissionError("publishing an ontology needs the reviewer role")
        v = self.get(vid)
        if v["status"] != "draft":
            raise OntologyError(f"only drafts can be published (this version is {v['status']})")
        if v["problems"]:
            raise OntologyError("fix these problems first: " + "; ".join(v["problems"][:5]))
        if self.svc.config.policy("policy.review.separation_of_duties") and v["created_by"] == ident.username:
            raise OntologyError("separation of duties: someone other than the author must publish")
        with self.svc.db.session() as s:
            for old in s.scalars(select(OntologyVersion).where(OntologyVersion.ontology == v["ontology"], OntologyVersion.status == "published")):
                old.status = "retired"
            r = s.get(OntologyVersion, vid)
            r.status, r.published_by, r.published_at = "published", ident.username, utcnow()
        self.svc.audit.record(ident.username, "ontology.version.published", target=vid, details={"ontology": v["ontology"], "version": v["version"]})
        return self.get(vid)

    def diff(self, a: str, b: str) -> dict:
        va, vb = self.get(a), self.get(b)

        def d(x: str | None, y: str | None, name: str) -> str:
            return "".join(difflib.unified_diff((x or "").splitlines(True), (y or "").splitlines(True),
                                                f"{name}@{va['version']}", f"{name}@{vb['version']}"))
        ca = {c["name"] for c in va.get("view", {}).get("classes", [])}
        cb = {c["name"] for c in vb.get("view", {}).get("classes", [])}
        return {"schema": d(va["schema_yaml"], vb["schema_yaml"], "schema"), "mapping": d(va["mapping_yaml"], vb["mapping_yaml"], "mapping"),
                "classes_added": sorted(cb - ca), "classes_removed": sorted(ca - cb)}

    # ------------------------------------------------------------------ assistant
    def propose(self, ident: Identity, model_id: str) -> dict:
        """Proposals for datasets of a published model that the ontology does not map yet.
        Heuristic from the model's structure; an LLM, when configured, may rename and describe,
        and its suggestions are validated (class-name pattern, parent from a fixed set)."""
        model = self._model_doc(model_id)
        if model is None:
            raise OntologyError(f"model {model_id!r} is not published")
        current = self.active(model_id=model_id)
        mapped: set[str] = set()
        existing: set[str] = set()
        if current:
            parsed = self.parse(current["schema_yaml"], current["mapping_yaml"], model_id)
            if "graph" in parsed:
                existing = {n.key for n in parsed["graph"].nodes if n.label == "Class"}
                mapped = {e.ossie_element for e in parsed["mapping"].entities} if parsed.get("mapping") else set()
        metric_text = " ".join(f"{m.get('dataset') or ''} {m.get('expression') or ''} {json.dumps(m.get('expression_ast') or '')}" for m in model.get("metrics", []))
        metric_ds = {d["name"] for d in model.get("datasets", []) if re.search(rf"\b{re.escape(d['name'])}\b", metric_text)}
        proposals = []
        for ds in model.get("datasets", []):
            if ds["name"] in mapped:
                continue
            fields = ds.get("fields", [])
            ids = [f["name"] for f in fields if f.get("role") == "identifier"] or [f["name"] for f in fields[:1]]
            has_time = any(f.get("role") == "time" or str(f.get("datatype") or "").lower() in ("date", "datetime", "timestamp") for f in fields)
            kind = "event" if (ds["name"] in metric_ds and has_time) else "entity"
            display = [f["name"] for f in fields if f.get("role") == "dimension" and "name" in f["name"].lower()][:1]
            name = _camel(ds["name"])
            if name in existing:
                name += "Record"
            reasons = [f"dataset {ds['name']} is not mapped to any class"]
            reasons.append("has measures and a time field, so it reads as events" if kind == "event" else "reads as a durable business entity")
            proposals.append({"id": ds["name"], "class": name, "parent": KIND_PARENT[kind], "kind": kind, "dataset": ds["name"],
                              "description": (ds.get("description") or "").strip()[:300], "primary": ids[:2], "display": display,
                              "rationale": "; ".join(reasons), "confidence": 0.7 if ids else 0.45, "source": "structure"})
        for rel in model.get("relationships", []):
            proposals_rel = {"id": rel["name"], "class": _camel(rel["name"].split("__")[0]) + "To" + _camel(rel["name"].split("__")[-1]),
                             "parent": "Relationship", "kind": "relationship", "relationship": rel["name"],
                             "rationale": "verified join in the semantic model", "confidence": 0.6, "source": "structure"}
            if not current or rel["name"] not in (current.get("mapping_yaml") or ""):
                proposals.append(proposals_rel)
        llm = self._llm()
        if llm and proposals:
            proposals = self._refine(llm, model, proposals)
        self.svc.audit.record(ident.username, "ontology.proposed", target=model_id, details={"count": len(proposals), "llm": bool(llm)})
        return {"model": model_id, "base": current["id"] if current else None, "proposals": proposals, "llm": bool(llm)}

    def _llm(self):  # noqa: ANN202
        from semantic_forge.services.discovery import DiscoveryService
        d = DiscoveryService(self.svc)
        return d.llm() if d.llm_ready() else None

    @staticmethod
    def _refine(llm, model: dict, proposals: list[dict]) -> list[dict]:  # noqa: ANN001
        system = ("You name ontology classes for a semantic model. For each proposal return a better CamelCase class name, a one-sentence "
                  "business description and a parent from EnterpriseEntity, Event, InformationAsset, SemanticConcept, Relationship. "
                  'Reply as JSON {"proposals":[{"id":..,"class":..,"description":..,"parent":..}]}.')
        user = json.dumps({"model": model.get("name"), "proposals": [{k: p.get(k) for k in ("id", "class", "parent", "description", "dataset")} for p in proposals]})
        try:
            out = llm.complete_json(system, user)
        except Exception:  # noqa: BLE001 - keep the structural proposals
            return proposals
        by_id = {p["id"]: p for p in proposals}
        for r in (out or {}).get("proposals", []) if isinstance(out, dict) else []:
            p = by_id.get(r.get("id"))
            if not p:
                continue
            if isinstance(r.get("class"), str) and _CLASS.match(r["class"]):
                p["class"] = r["class"]
            if r.get("parent") in KIND_PARENT.values() or (r.get("parent") == "Relationship" and p["kind"] == "relationship"):
                if (p["kind"] == "relationship") == (r["parent"] == "Relationship"):
                    p["parent"] = r["parent"]
            if isinstance(r.get("description"), str):
                p["description"] = r["description"][:300]
            p["source"] = "structure + LLM"
        return proposals

    def apply(self, ident: Identity, model_id: str, accepted: list[dict], ontology: str | None = None) -> dict:
        """Turn accepted proposals into a new draft version (the base ontology for the model, or a new one)."""
        base = self.active(model_id=model_id)
        if base:
            schema = yaml.safe_load(base["schema_yaml"])
            mapping = yaml.safe_load(base["mapping_yaml"] or "") or {"model": model_id, "ontology_version": "", "entities": []}
        else:
            name = ontology or re.sub(r"[^a-z0-9_]", "_", model_id.lower())
            schema = {"id": f"https://w3id.org/semantic-forge/ontology/customers/{name}", "name": name, "version": "1.0.0",
                      "prefixes": {"linkml": "https://w3id.org/linkml/", name: f"https://w3id.org/semantic-forge/ontology/customers/{name}/"},
                      "default_prefix": name, "default_range": "string", "imports": ["linkml:types", "sf_core"], "classes": {}}
            mapping = {"model": model_id, "ontology_version": f"{name}@1.0.0", "entities": [], "relationships": []}
        schema.setdefault("classes", {})
        mapping.setdefault("entities", [])
        mapping.setdefault("relationships", [])
        for p in accepted:
            cls = str(p.get("class", ""))
            if not _CLASS.match(cls):
                raise OntologyError(f"{cls!r} is not a valid class name (CamelCase letters and digits)")
            parent = p.get("parent")
            if parent not in (*KIND_PARENT.values(), "Relationship"):
                raise OntologyError(f"parent {parent!r} is not allowed")
            schema["classes"][cls] = {"is_a": parent, **({"description": p["description"]} if p.get("description") else {})}
            if p.get("dataset"):
                ent = {"ossie_element": p["dataset"], "class": cls, "identifiers": {"primary": list(p.get("primary") or [])}}
                if p.get("display"):
                    ent["identifiers"]["display"] = list(p["display"])
                mapping["entities"] = [e for e in mapping["entities"] if e.get("ossie_element") != p["dataset"]] + [ent]
            elif p.get("relationship"):
                mapping["relationships"] = [r for r in mapping["relationships"] if r.get("ossie_relationship") != p["relationship"]] + \
                    [{"ossie_relationship": p["relationship"], "edge": cls}]
        dump = lambda d: yaml.safe_dump(d, sort_keys=False, allow_unicode=True)  # noqa: E731
        if not base:
            schema.pop("version", None)
        return self.create(ident, schema_yaml=dump(schema), mapping_yaml=dump(mapping), model_id=model_id,
                           notes=f"{len(accepted)} assistant proposal(s) accepted", source="assistant")

    # ------------------------------------------------------------------ demo seeding
    def seed(self, actor: str, model_id: str, schema_yaml: str, mapping_yaml: str) -> str | None:
        with self.svc.db.session() as s:
            if s.scalars(select(OntologyVersion).where(OntologyVersion.model_id == model_id).limit(1)).first():
                return None
        system = Identity(actor, frozenset({Role.ADMIN}), "system")
        v = self.create(system, schema_yaml=schema_yaml, mapping_yaml=mapping_yaml, model_id=model_id, notes="demo pack ontology", source="pack")
        with self.svc.db.session() as s:
            r = s.get(OntologyVersion, v["id"])
            r.status, r.published_by, r.published_at = "published", actor, utcnow()
        return v["id"]
