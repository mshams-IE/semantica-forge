"""Backups of everything Semantic Forge stores, and an offline restore.

A backup is a zip with a manifest (format, app version, migration revision, SHA-256 per file):
the application database and the document index copied with SQLite's online backup API, and
the Helios directory (registry database, published Ossie artifacts, run documents). Secrets stay
encrypted inside the database; restoring them needs the same ``SF_SECRET_KEY``. With PostgreSQL
the application database is not included: back it up with your database tooling.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from semantic_forge import __version__

FORMAT = "semantic-forge-backup/1"


def _sqlite_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(src) as a, sqlite3.connect(dst) as b:
        a.backup(b)


def _copy_tree(src: Path, prefix: Path, work: Path) -> None:
    if not src.exists():
        return
    for f in src.rglob("*"):
        if f.is_file() and not f.name.endswith(("-wal", "-shm", "-journal")):
            rel = prefix / f.relative_to(src)
            if f.suffix in (".db", ".sqlite", ".sqlite3"):
                _sqlite_copy(f, work / rel)
            else:
                (work / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, work / rel)


def create(svc, actor: str) -> Path:  # noqa: ANN001
    from semantic_forge.migrations import current
    app = svc.app
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out_dir = app.data_dir / "backups"
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"semantic-forge-{stamp}.zip"
    work = Path(tempfile.mkdtemp(prefix="sf-backup-"))
    try:
        notes = []
        if app.db_url.startswith("sqlite"):
            _sqlite_copy(Path(app.db_url.split("///", 1)[1]), work / "app.db")
        else:
            notes.append("application database is PostgreSQL: back it up with pg_dump")
        docs = app.data_dir / "documents.db"
        if docs.exists():
            _sqlite_copy(docs, work / "documents.db")
        _copy_tree(app.helios_dir, Path("helios"), work)
        _copy_tree(app.data_dir / "workspaces", Path("workspaces"), work)   # the Demo workspace's own databases and registry
        files = {str(p.relative_to(work)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(work.rglob("*")) if p.is_file()}
        manifest = {"format": FORMAT, "app_version": __version__, "created_at": stamp, "created_by": actor,
                    "migration": current(app.db_url) if app.db_url.startswith("sqlite") else None, "mode": app.mode.value,
                    "files": files, "notes": notes,
                    "secrets": "encrypted in app.db; restore with the same SF_SECRET_KEY (demo key file is not included)"}
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", json.dumps(manifest, indent=1))
            for rel in files:
                z.write(work / rel, rel)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    svc.audit.record(actor, "admin.backup", target=target.name, details={"files": len(files), "bytes": target.stat().st_size})
    return target


def verify(archive: Path) -> dict:
    with zipfile.ZipFile(archive) as z:
        names = set(z.namelist())
        if "manifest.json" not in names:
            raise ValueError("not a Semantic Forge backup (no manifest)")
        manifest = json.loads(z.read("manifest.json"))
        if manifest.get("format") != FORMAT:
            raise ValueError(f"unsupported backup format {manifest.get('format')!r}")
        for rel, sha in manifest["files"].items():
            if rel.startswith(("/", "..")) or ".." in Path(rel).parts:
                raise ValueError(f"unsafe path in backup: {rel}")
            if rel not in names or hashlib.sha256(z.read(rel)).hexdigest() != sha:
                raise ValueError(f"backup is damaged: {rel} does not match its checksum")
    return manifest


def restore(archive: Path, data_dir: Path, *, helios_dir: Path | None = None, force: bool = False) -> dict:
    """Restore into ``data_dir`` while the application is stopped. Existing data is moved aside."""
    manifest = verify(archive)
    helios_dir = helios_dir or data_dir / "helios"
    existing = [p for p in (data_dir / "app.db", data_dir / "documents.db", helios_dir, data_dir / "workspaces") if p.exists()]
    if existing and not force:
        raise FileExistsError("the data directory already has data; pass --force to move it aside and restore")
    aside = None
    if existing:
        aside = data_dir / f"pre-restore-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
        aside.mkdir(parents=True)
        for p in existing:
            shutil.move(str(p), aside / p.name)
    with zipfile.ZipFile(archive) as z:
        for rel in manifest["files"]:
            dest = (helios_dir / Path(rel).relative_to("helios")) if rel.startswith("helios/") else data_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(z.read(rel))
    return {"restored": len(manifest["files"]), "moved_aside": str(aside) if aside else None, "manifest": {k: manifest[k] for k in ("created_at", "app_version", "migration")}}
