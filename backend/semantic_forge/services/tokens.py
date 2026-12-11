"""Personal access tokens for agents.

A token reads ``sfpat_<id>_<secret>``. Only SHA-256(secret) is stored, the secret is shown once
at creation, and verification is constant-time. A token always acts as the person who created
it — never as a shared service identity — and can be narrowed to some tools and models.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta
from typing import Any

from sqlalchemy import desc, select

from semantic_forge.db import ApiToken, utcnow
from semantic_forge.security.identity import Identity, Role

PREFIX = "sfpat_"


class TokenError(Exception):
    pass


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


class TokenService:
    def __init__(self, svc):  # noqa: ANN001
        self.svc = svc
        self._hits: dict[str, deque] = defaultdict(deque)

    # ------------------------------------------------------------------ lifecycle
    def create(self, ident: Identity, name: str, days: int, tools: list[str] | None, models: list[str] | None) -> dict:
        if not ident.has(Role.CONSUMER, Role.MODELER, Role.REVIEWER):
            raise TokenError("you need a role before you can create an agent token")
        name = (name or "").strip()
        if not 1 <= len(name) <= 120:
            raise TokenError("give the token a name of 1 to 120 characters")
        cap = int(self.svc.config.policy("policy.mcp.token_max_days"))
        if not 1 <= days <= cap:
            raise TokenError(f"token lifetime must be between 1 and {cap} days (governance policy)")
        tid, secret = secrets.token_hex(8), secrets.token_urlsafe(32)
        with self.svc.db.session() as s:
            s.add(ApiToken(id=tid, name=name, owner=ident.username, secret_hash=_hash(secret), allowed_tools=tools or None,
                           allowed_models=models or None, expires_at=utcnow() + timedelta(days=days), use_count=0))
        self.svc.audit.record(ident.username, "token.created", target=tid, details={"name": name, "days": days, "tools": tools, "models": models})
        return {**self.get(tid), "token": f"{PREFIX}{tid}_{secret}"}  # the only time the secret leaves the server

    def revoke(self, ident: Identity, tid: str) -> dict:
        with self.svc.db.session() as s:
            t = s.get(ApiToken, tid)
            if not t or (t.owner != ident.username and not ident.has(Role.ADMIN)):
                raise TokenError("no such token")
            if t.revoked_at is None:
                t.revoked_at, t.revoked_by = utcnow(), ident.username
        self.svc.audit.record(ident.username, "token.revoked", target=tid)
        return self.get(tid)

    def get(self, tid: str) -> dict:
        with self.svc.db.session() as s:
            t = s.get(ApiToken, tid)
            if not t:
                raise TokenError("no such token")
            return self._dict(t)

    def list(self, ident: Identity, everyone: bool = False) -> list[dict]:
        with self.svc.db.session() as s:
            q = select(ApiToken).order_by(desc(ApiToken.created_at))
            if not (everyone and ident.has(Role.ADMIN)):
                q = q.where(ApiToken.owner == ident.username)
            return [self._dict(t) for t in s.scalars(q)]

    @staticmethod
    def _dict(t: ApiToken) -> dict[str, Any]:
        now = utcnow()
        state = "revoked" if t.revoked_at else "expired" if t.expires_at <= now else "active"
        return {"id": t.id, "name": t.name, "owner": t.owner, "hint": f"{PREFIX}{t.id}_…", "tools": t.allowed_tools, "models": t.allowed_models,
                "created_at": t.created_at.isoformat(), "expires_at": t.expires_at.isoformat(), "state": state,
                "last_used_at": t.last_used_at.isoformat() if t.last_used_at else None, "use_count": t.use_count,
                "revoked_by": t.revoked_by}

    # ------------------------------------------------------------------ verification
    def verify(self, raw: str) -> tuple[Identity, dict]:
        """The identity a presented token acts as, or TokenError. Roles are read now, so
        revoking a person's role takes effect for their tokens immediately."""
        if not raw.startswith(PREFIX) or raw.count("_") < 2:
            raise TokenError("malformed token")
        tid, _, secret = raw[len(PREFIX):].partition("_")
        with self.svc.db.session() as s:
            t = s.get(ApiToken, tid)
            ok = t is not None and hmac.compare_digest(t.secret_hash, _hash(secret))
            if not ok:
                raise TokenError("unknown token")
            if t.revoked_at is not None:
                raise TokenError("token revoked")
            if t.expires_at <= utcnow():
                raise TokenError("token expired")
            t.last_used_at, t.use_count = utcnow(), t.use_count + 1
            info = self._dict(t)
        roles = self.svc.roles.roles_for(info["owner"])
        return Identity(info["owner"], roles, "token", None), info

    def rate_ok(self, tid: str) -> bool:
        limit = int(self.svc.config.policy("policy.mcp.rate_per_minute"))
        q, now = self._hits[tid], time.monotonic()
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True
