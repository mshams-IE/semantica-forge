"""Document intelligence: search with access control and warehouse-verified identifiers.

Adapters: ``builtin`` (SQLite FTS5 index in the data directory) or ``http`` (an enterprise search
endpoint that receives the verified user and enforces its own ACLs). Identifiers in documents —
equipment numbers, tags, manufacturer and model numbers — are matched against the identifier
columns the active ontology mappings declare, read from the warehouse **as the caller** through
Helios's data policy. Nothing is matched with a service identity.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import yaml

from semantic_forge.security.identity import Identity, Role

_PLAIN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_TABLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){0,2}$")
_CANDIDATE = re.compile(r"\b(?:[A-Z]{1,3}-\d{2,4}[A-Z]?|\d{7,10})\b")   # tag-like or equipment-number-like
_WORD = re.compile(r"[\w\-]+", re.UNICODE)


class DocumentError(Exception):
    pass


# ---------------------------------------------------------------------- adapters
class BuiltinIndex:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        with self._conn() as c:
            c.execute("CREATE TABLE IF NOT EXISTS docs (id TEXT PRIMARY KEY, title TEXT, doc_type TEXT, source TEXT, acl TEXT, updated TEXT, body TEXT)")
            c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(id UNINDEXED, title, body, tokenize='unicode61')")

    def _conn(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.path)

    def upsert(self, docs: list[dict]) -> int:
        with self._lock, self._conn() as c:
            for d in docs:
                c.execute("DELETE FROM docs WHERE id = ?", (d["id"],))
                c.execute("DELETE FROM docs_fts WHERE id = ?", (d["id"],))
                c.execute("INSERT INTO docs VALUES (?,?,?,?,?,?,?)", (d["id"], d["title"], d.get("doc_type", ""), d.get("source", ""),
                                                                    json.dumps(d.get("acl") or ["consumer"]), d.get("updated", ""), d["body"]))
                c.execute("INSERT INTO docs_fts (id, title, body) VALUES (?,?,?)", (d["id"], d["title"], d["body"]))
        return len(docs)

    def delete(self, doc_id: str) -> bool:
        with self._lock, self._conn() as c:
            c.execute("DELETE FROM docs_fts WHERE id = ?", (doc_id,))
            return c.execute("DELETE FROM docs WHERE id = ?", (doc_id,)).rowcount > 0

    def count(self) -> int:
        with self._conn() as c:
            return c.execute("SELECT count(*) FROM docs").fetchone()[0]

    def search(self, query: str, limit: int) -> list[dict]:
        words = [w for w in _WORD.findall(query) if len(w) > 1][:12]
        if not words:
            return []
        rows: list = []
        with self._conn() as c:
            for joiner in (" ", " OR "):   # all words first, then any word
                fts = joiner.join('"' + w.replace('"', "") + '"' for w in words)
                rows = c.execute(
                    "SELECT d.id, d.title, d.doc_type, d.source, d.acl, d.updated, d.body, "
                    "snippet(docs_fts, 2, '[[', ']]', ' … ', 18), bm25(docs_fts) FROM docs_fts JOIN docs d ON d.id = docs_fts.id "
                    "WHERE docs_fts MATCH ? ORDER BY bm25(docs_fts) LIMIT ?", (fts, limit * 3)).fetchall()
                if rows:
                    break
        return [{"id": r[0], "title": r[1], "doc_type": r[2], "source": r[3], "acl": json.loads(r[4]), "updated": r[5],
                 "body": r[6], "snippet": r[7], "score": round(-r[8], 3), "url": None} for r in rows]


class HttpAdapter:
    def __init__(self, url: str, token: str | None, transport: httpx.BaseTransport | None = None, verify: Any = True):
        self.url, self.token, self.transport, self.verify = url, token, transport, verify

    def search(self, query: str, user: str, limit: int) -> list[dict]:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        with httpx.Client(transport=self.transport, timeout=15, verify=self.verify) as c:
            r = c.post(self.url, json={"query": query, "user": user, "limit": limit}, headers=headers)
        if r.status_code in (401, 403):
            raise DocumentError(f"the search endpoint refused the request ({r.status_code})")
        r.raise_for_status()
        out = []
        for x in (r.json() or {}).get("results", [])[:limit * 3]:
            if not isinstance(x, dict) or not x.get("id"):
                continue
            out.append({"id": str(x["id"]), "title": str(x.get("title") or x["id"])[:300], "doc_type": str(x.get("doc_type") or ""),
                        "source": str(x.get("source") or "enterprise search"), "acl": x.get("acl") or None, "updated": str(x.get("updated") or ""),
                        "body": str(x.get("text") or x.get("snippet") or ""), "snippet": str(x.get("snippet") or "")[:600],
                        "score": x.get("score"), "url": x.get("url") if str(x.get("url") or "").startswith(("https://", "http://")) else None})
        return out


# ---------------------------------------------------------------------- service
class DocumentService:
    _cache: dict[tuple, tuple[float, dict]] = {}
    TTL = 600

    def __init__(self, svc, transport: httpx.BaseTransport | None = None):  # noqa: ANN001
        self.svc = svc
        self.transport = transport or getattr(svc, "doc_transport", None)

    @property
    def adapter_name(self) -> str:
        return str(self.svc.config.policy("app.documents.adapter") or "off")

    def enabled(self) -> bool:
        return self.adapter_name in ("builtin", "http")

    def index(self) -> BuiltinIndex:
        return BuiltinIndex(self.svc.data_home / "documents.db")     # each workspace has its own index

    def _adapter(self):  # noqa: ANN202
        if self.adapter_name == "builtin":
            return self.index()
        if self.adapter_name == "http":
            url = self.svc.config.policy("app.documents.http_url")
            if not url:
                raise DocumentError("the document search endpoint URL is not configured")
            return HttpAdapter(url, self.svc.secrets.get("app.documents.http_token"), self.transport)
        raise DocumentError("document search is turned off (Admin → Document intelligence)")

    def status(self) -> dict:
        out = {"adapter": self.adapter_name, "enabled": self.enabled()}
        if self.adapter_name == "builtin":
            out["documents"] = self.index().count()
        if self.adapter_name == "http":
            out["endpoint"] = self.svc.config.policy("app.documents.http_url")
        out["verification"] = bool(self.svc.config.policy("app.documents.verify_identifiers"))
        return out

    @staticmethod
    def readable(ident: Identity, acl: list[str] | None) -> bool:
        if acl is None or ident.has(Role.ADMIN):
            return True                       # http results without an ACL were already filtered by the endpoint
        return any(ident.has(Role(r)) for r in acl if r in Role._value2member_map_)

    def search(self, ident: Identity, query: str, limit: int = 10, verify: bool = True) -> dict:
        query = (query or "").strip()[:500]
        if len(query) < 2:
            raise DocumentError("type at least two characters")
        started = time.monotonic()
        raw = self._adapter().search(query, ident.username, limit) if self.adapter_name == "http" else self._adapter().search(query, limit)
        visible = [d for d in raw if self.readable(ident, d.get("acl"))][:limit]
        index, sources = ({}, [])
        if verify and visible and self.svc.config.policy("app.documents.verify_identifiers"):
            index, sources = self.identifier_index(ident)
        for d in visible:
            d["identifiers"] = self.match(d.get("body") or d.get("snippet") or "", index, d["id"]) if verify else []
            d["restricted"] = d.get("acl") is not None and "consumer" not in (d.get("acl") or [])
            d.pop("body", None)
        self.svc.audit.record(ident.username, "documents.search", target=self.adapter_name,
                              details={"query": query[:120], "results": len(visible), "ms": int((time.monotonic() - started) * 1000)})
        return {"query": query, "adapter": self.adapter_name, "results": visible, "verified_against": sources,
                "ms": int((time.monotonic() - started) * 1000)}

    # ------------------------------------------------------------------ identifiers
    def identifier_index(self, ident: Identity) -> tuple[dict[str, list[dict]], list[dict]]:
        """value → where it lives, built from the active ontology mappings, read as the caller."""
        from semantic_forge.services.ontology import OntologyService
        onto = OntologyService(self.svc)
        index: dict[str, list[dict]] = {}
        sources: list[dict] = []
        for v in onto.list():
            if v["status"] != "published" or not v["model_id"]:
                continue
            full = onto.active(ontology=v["ontology"])
            key = (ident.username, full["id"] if full else v["id"])
            hit = self._cache.get(key)
            if hit and time.monotonic() - hit[0] < self.TTL:
                part, src = hit[1]["index"], hit[1]["sources"]
            else:
                part, src = self._build(ident, full)
                self._cache[key] = (time.monotonic(), {"index": part, "sources": src})
            for k, vals in part.items():
                index.setdefault(k, []).extend(vals)
            sources += src
        return index, sources

    def _build(self, ident: Identity, version: dict | None) -> tuple[dict, list]:
        if not version or not version.get("mapping_yaml"):
            return {}, []
        mapping = yaml.safe_load(version["mapping_yaml"]) or {}
        model_id = version["model_id"]
        model = self._model(model_id)
        if model is None:
            return {}, []
        tables = {d["name"]: d.get("source") or d.get("table") for d in model.get("datasets", [])}
        index: dict[str, list[dict]] = {}
        sources = []
        for ent in mapping.get("entities", []):
            ids = ent.get("identifiers") or {}
            cols = list(dict.fromkeys([*ids.get("primary", []), *ids.get("display", []), *ids.get("aliases", [])]))
            templates = ids.get("alias_templates", [])
            tcols = [c for t in templates for c in re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", t)]
            allcols = list(dict.fromkeys(cols + tcols))
            table = tables.get(ent.get("ossie_element"))
            if not allcols or not table or not _TABLE.match(table) or not all(_PLAIN.match(c) for c in allcols):
                continue
            try:
                per_col = {c: self._governed_select(ident, model_id, ent["ossie_element"], table, [c]) for c in cols}
                trows = self._governed_select(ident, model_id, ent["ossie_element"], table, list(dict.fromkeys(tcols))) if templates else []
            except PermissionError as exc:
                sources.append({"class": ent["class"], "dataset": ent["ossie_element"], "status": "denied", "reason": str(exc)})
                continue
            count = 0
            for c, rows in per_col.items():
                for (val,) in rows:
                    if isinstance(val, str | int) and not isinstance(val, bool) and len(str(val).strip()) >= 4:
                        count += 1
                        index.setdefault(str(val).strip().lower(), []).append(
                            {"class": ent["class"], "dataset": ent["ossie_element"], "column": c, "value": str(val).strip()})
            tnames = list(dict.fromkeys(tcols))
            for row in trows:
                rec = dict(zip(tnames, row, strict=False))
                for t in templates:
                    try:
                        val = t.format(**rec)
                    except (KeyError, IndexError):
                        continue
                    if "None" not in val and len(val) >= 6:
                        count += 1
                        index.setdefault(val.strip().lower(), []).append(
                            {"class": ent["class"], "dataset": ent["ossie_element"], "column": t, "value": val.strip()})
            sources.append({"class": ent["class"], "dataset": ent["ossie_element"], "status": "ok", "values": count})
        return index, sources

    def _model(self, model_id: str) -> dict | None:
        from semantic_forge.services.ontology import OntologyService
        return OntologyService(self.svc)._model_doc(model_id)

    def _governed_select(self, ident: Identity, model_id: str, dataset: str, table: str, cols: list[str]) -> list[tuple]:
        from helios_cortex.data_authorization import DataAction, DataResource
        from helios_serve.tools import model_connection
        stores = self.svc.helios.stores
        registered = stores.registry.model(model_id)
        if registered is None:
            raise PermissionError(f"model {model_id!r} is not registered")
        connection, conflict = model_connection(stores.settings, stores.registry, registered)
        if conflict:
            raise PermissionError(conflict)
        engine = stores.engines(connection)
        if engine is None:
            raise PermissionError("no warehouse connection for the model")
        refs = [r for r in registered.data_sources if not r.selected_assets or dataset in r.selected_assets]
        if len(refs) != 1:
            raise PermissionError(f"dataset {dataset!r} is not uniquely authorized by the model")
        caller = self.svc.helios.caller(ident)
        decision = stores.data_policy.can_access(caller, DataResource(refs[0].data_source_id, dataset, engine.identity_mode), DataAction.QUERY_EXECUTE)
        if not decision.allowed:
            raise PermissionError(decision.reason)
        sql = f"SELECT DISTINCT {', '.join(cols)} FROM {table} LIMIT 20000"  # noqa: S608 - names validated against plain patterns
        return [tuple(r) for r in engine.query(sql, caller, limit=20000).rows]

    @staticmethod
    def match(text: str, index: dict[str, list[dict]], own_id: str = "") -> list[dict]:
        low = text.lower()
        found: dict[str, dict] = {}
        for value, places in index.items():
            if value in low and re.search(rf"(?<![\w\-]){re.escape(value)}(?![\w\-])", low):
                p = places[0]
                found[value] = {"text": p["value"], "status": "verified", "class": p["class"], "dataset": p["dataset"],
                                "column": p["column"], "matches": len(places),
                                "key": p["value"] if len(places) == 1 else f"{len(places)} records"}
        for cand in set(_CANDIDATE.findall(text)):
            if cand.lower() not in found and not any(cand.lower() in k for k in found) and cand != own_id:
                found[cand.lower()] = {"text": cand, "status": "not_found",
                                       "note": "looks like an identifier but is not in the warehouse data you can see"}
        return sorted(found.values(), key=lambda x: (x["status"] != "verified", x["text"]))

    def related(self, ident: Identity, values: list[str], limit: int = 5) -> list[dict]:
        """Documents that mention values from an answer (used by Ask). The values came from the
        warehouse as this user, so a mention is already a verified identifier."""
        if not self.enabled() or not values:
            return []
        out: dict[str, dict] = {}
        for v in values[:10]:
            try:
                res = self._adapter().search(v, ident.username, 5) if self.adapter_name == "http" else self._adapter().search(v, 5)
            except (DocumentError, httpx.HTTPError):
                return []
            for d in res:
                if self.readable(ident, d.get("acl")) and v.lower() in (d.get("body") or d.get("snippet") or "").lower():
                    out.setdefault(d["id"], {"id": d["id"], "title": d["title"], "doc_type": d.get("doc_type"), "url": d.get("url"), "mentions": []})
                    out[d["id"]]["mentions"].append(v)
        return list(out.values())[:limit]
