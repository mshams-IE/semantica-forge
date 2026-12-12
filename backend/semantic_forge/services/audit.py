"""The application audit trail, and a Helios AuditSink that writes into it."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import desc, func, select

from semantic_forge.db import AuditEvent, Database
from semantic_forge.security.redaction import redact

log = logging.getLogger("semantic_forge.audit")


OWN = object()      # sentinel: "this log's workspace"; pass workspace=None for every workspace


class AuditLog:
    """One trail for the whole installation. Each workspace writes through its own view, so
    every event records where it happened, and reads default to that workspace."""

    def __init__(self, db: Database, workspace: str = "live"):
        self.db, self.workspace = db, workspace

    def for_workspace(self, workspace: str) -> AuditLog:
        return AuditLog(self.db, workspace)

    def record(self, actor: str, action: str, *, target: str | None = None, outcome: str = "ok",
               details: dict[str, Any] | None = None) -> None:
        clean = redact(details or {})
        with self.db.session() as s:
            s.add(AuditEvent(actor=actor, action=action, target=target, outcome=outcome, details=clean, workspace=self.workspace))
        log.info("audit workspace=%s actor=%s action=%s target=%s outcome=%s", self.workspace, actor, action, target, outcome)

    def _scope(self, q, workspace):  # noqa: ANN001, ANN202
        ws = self.workspace if workspace is OWN else workspace
        return q.where(AuditEvent.workspace == ws) if ws else q

    def recent(self, limit: int = 100, action_prefix: str | None = None, actor: str | None = None, workspace: Any = OWN) -> list[dict]:
        with self.db.session() as s:
            q = self._scope(select(AuditEvent).order_by(desc(AuditEvent.id)).limit(min(limit, 1000)), workspace)
            if action_prefix:
                q = q.where(AuditEvent.action.startswith(action_prefix))
            if actor:
                q = q.where(AuditEvent.actor == actor)
            return [{"id": e.id, "at": e.at.isoformat(), "actor": e.actor, "action": e.action, "target": e.target,
                     "outcome": e.outcome, "details": e.details, "workspace": e.workspace} for e in s.scalars(q)]

    def counts(self, action_prefix: str, outcome: str | None = None, workspace: Any = OWN) -> int:
        with self.db.session() as s:
            q = self._scope(select(func.count(AuditEvent.id)).where(AuditEvent.action.startswith(action_prefix)), workspace)
            if outcome:
                q = q.where(AuditEvent.outcome == outcome)
            return int(s.scalar(q) or 0)


class HeliosAuditSink:
    """Helios's AuditSink protocol: every tool call Helios audits lands in our trail."""

    def __init__(self, audit: AuditLog):
        self.audit = audit

    def record(self, event: Any) -> None:  # helios_cortex.audit_sink.AuditRecord
        d = event.as_dict()
        outcome = str(d.get("outcome", "ok")).lower()
        self.audit.record(d.get("caller") or "unknown", f"helios.{d.get('action')}", target=d.get("model"),
                          outcome={"success": "ok", "denied": "denied"}.get(outcome, "error"),
                          details={k: d.get(k) for k in ("row_count", "sql_fingerprint", "error_code", "duration_ms")})
