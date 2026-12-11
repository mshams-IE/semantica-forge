"""Application roles. Administrators named in SF_ADMIN_USERS always hold the admin role;
others are granted roles by an administrator. Anyone signed in without a grant is a
consumer. Data access itself is never decided here: the warehouse (Ranger) decides it
for the user each query runs as."""
from __future__ import annotations

from sqlalchemy import delete, select

from semantic_forge.app_settings import AppSettings, AuthMode
from semantic_forge.db import Database, RoleAssignment
from semantic_forge.security.identity import Role


class RoleService:
    def __init__(self, app: AppSettings, db: Database):
        self.app, self.db = app, db

    def roles_for(self, username: str) -> frozenset[Role]:
        roles = {Role.CONSUMER}
        if username in self.app.admins or (self.app.auth_mode is AuthMode.LOCAL and username == self.app.local_user):
            roles.add(Role.ADMIN)
        with self.db.session() as s:
            for r in s.scalars(select(RoleAssignment.role).where(RoleAssignment.username == username)):
                try:
                    roles.add(Role(r))
                except ValueError:
                    continue
        return frozenset(roles)

    def assignments(self) -> list[dict]:
        with self.db.session() as s:
            rows = s.scalars(select(RoleAssignment).order_by(RoleAssignment.username)).all()
            out = [{"username": r.username, "role": r.role, "granted_by": r.granted_by, "granted_at": r.granted_at.isoformat(),
                    "managed": False} for r in rows]
        out += [{"username": u, "role": "admin", "granted_by": "SF_ADMIN_USERS", "granted_at": None, "managed": True}
                for u in sorted(self.app.admins)]
        return out

    def grant(self, username: str, role: Role, actor: str) -> None:
        with self.db.session() as s:
            exists = s.scalar(select(RoleAssignment).where(RoleAssignment.username == username, RoleAssignment.role == role.value))
            if not exists:
                s.add(RoleAssignment(username=username, role=role.value, granted_by=actor))

    def revoke(self, username: str, role: Role) -> None:
        with self.db.session() as s:
            s.execute(delete(RoleAssignment).where(RoleAssignment.username == username, RoleAssignment.role == role.value))
