"""Application roles. Administrators named in SF_ADMIN_USERS always hold the admin role;
others are granted roles by an administrator. Anyone signed in without a grant is a
consumer.

First administrator: when no administrator exists yet (none in SF_ADMIN_USERS, none
granted), the first person to sign in becomes administrator, exactly once. In enterprise
mode this only happens through the Workbench proxy and only for a project editor (RW);
other enterprise sign-in modes must name administrators in SF_ADMIN_USERS. Data access itself is never decided here: the warehouse (Ranger) decides it
for the user each query runs as."""
from __future__ import annotations

from sqlalchemy import delete, select

from semantic_forge.app_settings import AppSettings, AuthMode
from semantic_forge.app_settings import Mode
from semantic_forge.db import ConfigEntry, Database, RoleAssignment, utcnow
from semantic_forge.security.identity import Role


class RoleService:
    def __init__(self, app: AppSettings, db: Database):
        self.app, self.db = app, db

    def roles_for(self, username: str) -> frozenset[Role]:
        roles = {Role.CONSUMER}
        if username in self.app.admins or (self.app.auth_mode is AuthMode.LOCAL and username == self.app.local_username):
            roles.add(Role.ADMIN)
        with self.db.session() as s:
            for r in s.scalars(select(RoleAssignment.role).where(RoleAssignment.username == username)):
                try:
                    roles.add(Role(r))
                except ValueError:
                    continue
        return frozenset(roles)

    BOOTSTRAP_KEY = "app.bootstrap_admin"

    def bootstrap_admin(self, username: str, permission: str | None) -> bool:
        """Make ``username`` the first administrator if there is none yet. Returns True if granted."""
        if self.app.admins or self.app.auth_mode is AuthMode.LOCAL:
            return False
        if self.app.mode is Mode.ENTERPRISE and not (self.app.auth_mode is AuthMode.WORKBENCH and permission == "RW"):
            return False
        with self.db.session() as s:
            if s.get(ConfigEntry, self.BOOTSTRAP_KEY) is not None:
                return False
            if s.scalar(select(RoleAssignment).where(RoleAssignment.role == Role.ADMIN.value).limit(1)) is not None:
                return False
        try:
            with self.db.session() as s:   # the primary key makes this a one-time claim, even under concurrent first requests
                s.add(ConfigEntry(key=self.BOOTSTRAP_KEY, value={"username": username, "at": utcnow().isoformat()},
                                  updated_by=username, updated_at=utcnow()))
        except Exception:  # noqa: BLE001 - someone else claimed it first
            return False
        self.grant(username, Role.ADMIN, "first sign-in")
        return True

    def first_admin(self) -> dict | None:
        with self.db.session() as s:
            row = s.get(ConfigEntry, self.BOOTSTRAP_KEY)
            return row.value if row else None

    def assignments(self) -> list[dict]:
        with self.db.session() as s:
            rows = s.scalars(select(RoleAssignment).order_by(RoleAssignment.username)).all()
            out = [{"username": r.username, "role": r.role, "granted_by": r.granted_by, "granted_at": r.granted_at.isoformat(),
                    "managed": False} for r in rows]
        source = "SF_ADMIN_USERS" if self.app.admin_users.strip() else "deployed the AMP"
        out += [{"username": u, "role": "admin", "granted_by": source, "granted_at": None, "managed": True}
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
