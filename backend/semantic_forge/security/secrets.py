"""Encrypted storage for UI-managed secrets.

Secrets are encrypted with Fernet (AES-128-CBC + HMAC) under SF_SECRET_KEY, a key the
platform manages outside the application (a Workbench project secret or the
customer's vault). Plaintext never leaves this module except to build Helios
settings in-process; API responses carry only ``set``/``fingerprint``.

In demo mode, with no SF_SECRET_KEY, a key is generated into the data directory so the
demo works offline; ``/api/health`` reports that as a warning. Enterprise mode refuses
to start without an external key (see AppSettings.problems).
"""
from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

from semantic_forge.app_settings import AppSettings, Mode
from semantic_forge.db import Database, SecretEntry, utcnow

log = logging.getLogger(__name__)


class SecretsUnavailable(RuntimeError):
    pass


class SecretStore:
    def __init__(self, settings: AppSettings, db: Database):
        self.db = db
        self.key_source = "external"
        key = settings.secret_key.get_secret_value() if settings.secret_key else None
        if key and settings.mode is Mode.DEMO:
            from semantic_forge.app_settings import fernet_key
            try:
                fernet_key(key)
            except ValueError as exc:
                log.warning("ignoring SF_SECRET_KEY in demo mode and using this installation's generated key: %s", exc)
                key = None
        if not key and settings.mode is Mode.DEMO:
            key = self._local_key(settings.data_dir / ".sf-demo-secret.key")
            self.key_source = "generated-demo-key"
        if key and self.key_source == "external":
            from semantic_forge.app_settings import fernet_key
            raw, kind = fernet_key(key)                 # ValueError with instructions for a bad value
            self.key_source = "external" if kind == "fernet" else "external-passphrase"
            self._fernet = Fernet(raw)
        else:
            self._fernet = Fernet(key.encode()) if key else None

    @staticmethod
    def _local_key(path: Path) -> str:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(Fernet.generate_key().decode())
            os.chmod(path, 0o600)
            log.warning("generated a demo secret key at %s; set SF_SECRET_KEY for real deployments", path)
        return path.read_text().strip()

    @property
    def available(self) -> bool:
        return self._fernet is not None

    def _require(self) -> Fernet:
        if not self._fernet:
            raise SecretsUnavailable("secret storage is disabled: set SF_SECRET_KEY")
        return self._fernet

    @staticmethod
    def fingerprint(value: str) -> str:
        return hashlib.sha256(value.encode()).hexdigest()[:8]

    def put(self, key: str, value: str, actor: str) -> None:
        token = self._require().encrypt(value.encode()).decode()
        with self.db.session() as s:
            row = s.get(SecretEntry, key)
            if row is None:
                row = SecretEntry(key=key)
                s.add(row)
            row.ciphertext, row.fingerprint, row.updated_by, row.updated_at = token, self.fingerprint(value), actor, utcnow()

    def delete(self, key: str) -> None:
        with self.db.session() as s:
            row = s.get(SecretEntry, key)
            if row:
                s.delete(row)

    def get(self, key: str) -> str | None:
        with self.db.session() as s:
            row = s.get(SecretEntry, key)
            if row is None:
                return None
            token = row.ciphertext
        try:
            return self._require().decrypt(token.encode()).decode()
        except InvalidToken:
            log.error("secret %s cannot be decrypted with the current SF_SECRET_KEY (was the key rotated?)", key)
            return None

    def describe(self) -> dict[str, dict]:
        """Which secrets are set, without their values."""
        with self.db.session() as s:
            rows = s.scalars(select(SecretEntry)).all()
            return {r.key: {"set": True, "fingerprint": r.fingerprint, "updated_by": r.updated_by,
                            "updated_at": r.updated_at.isoformat()} for r in rows}
