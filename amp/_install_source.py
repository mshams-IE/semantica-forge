"""Where AMP step 1 gets its Python packages, decided without anyone setting anything.

Order of preference:
1. ``SF_PIP_FIND_LINKS``: an explicit wheel directory (or archive).
2. A wheelhouse shipped inside the project: ``wheelhouse/`` or a single uploaded archive
   named ``wheelhouse*.zip`` / ``wheelhouse*.tar.gz`` (extracted once, automatically).
3. ``PIP_INDEX_URL`` (or a pip.conf index): an internal mirror such as Artifactory or Nexus.
4. The public index, if it answers within a few seconds.

When none of these works, the step stops with the exact action to take instead of waiting
for pip to time out.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "backend" / "requirements.lock"


@dataclass
class Source:
    kind: str                     # wheelhouse | mirror | online | none
    where: str = ""
    notes: list[str] = field(default_factory=list)

    def describe(self) -> str:
        return {"wheelhouse": f"offline wheelhouse at {self.where}", "mirror": f"package mirror {self.where}",
                "online": "public package index (pypi.org)", "none": "no package source"}[self.kind]


def _project() -> Path:
    return Path(os.environ.get("CDSW_PROJECT_DIR", ROOT))


def _extract(archive: Path, dest: Path) -> Path:
    """Extract an uploaded wheelhouse archive once, safely (no paths outside dest)."""
    if (dest / ".extracted-from").exists() and (dest / ".extracted-from").read_text() == f"{archive.name}:{archive.stat().st_size}":
        return dest
    tmp = dest.with_name(dest.name + ".partial")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            for n in z.namelist():
                if n.startswith("/") or ".." in Path(n).parts:
                    raise ValueError(f"unsafe path {n!r} in {archive.name}")
            z.extractall(tmp)  # noqa: S202 - every name was checked above
    else:
        with tarfile.open(archive) as t:
            for m in t.getmembers():
                if m.name.startswith("/") or ".." in Path(m.name).parts or m.issym() or m.islnk():
                    raise ValueError(f"unsafe entry {m.name!r} in {archive.name}")
            t.extractall(tmp)  # noqa: S202 - every member was checked above
    # an archive may wrap everything in one top-level folder
    inner = [p for p in tmp.iterdir() if p.name != ".extracted-from"]
    root = inner[0] if len(inner) == 1 and inner[0].is_dir() else tmp
    shutil.rmtree(dest, ignore_errors=True)
    shutil.move(str(root), dest)
    shutil.rmtree(tmp, ignore_errors=True)
    (dest / ".extracted-from").write_text(f"{archive.name}:{archive.stat().st_size}")
    return dest


def _wheel_dir(p: Path, project: Path) -> Path | None:
    if p.is_dir():
        return p
    if p.is_file() and (p.suffix == ".zip" or p.name.endswith((".tar.gz", ".tgz"))):
        return _extract(p, project / "wheelhouse")
    return None


def _reachable(url: str, timeout: float = 4.0) -> bool:
    u = urlsplit(url)
    host, port = u.hostname, u.port or (443 if u.scheme == "https" else 80)
    if not host:
        return False
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _pip_conf_index() -> str | None:
    try:
        out = subprocess.run([sys.executable, "-m", "pip", "config", "list"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"index-url='([^']+)'", out)
    return m[1] if m else None


def detect() -> Source:
    project = _project()
    explicit = os.environ.get("SF_PIP_FIND_LINKS", "").strip()
    if explicit:
        d = _wheel_dir(Path(explicit), project)
        if d is None:
            return Source("none", explicit, [f"SF_PIP_FIND_LINKS={explicit} is neither a directory nor a .zip/.tar.gz archive"])
        return Source("wheelhouse", str(d))
    for cand in [project / "wheelhouse", *sorted(project.glob("wheelhouse*.zip")), *sorted(project.glob("wheelhouse*.tar.gz")),
                 *sorted(project.glob("semantic-forge-wheelhouse*"))]:
        d = _wheel_dir(cand, project)
        if d is not None and any(d.glob("*.whl")):
            return Source("wheelhouse", str(d))
    mirror = os.environ.get("PIP_INDEX_URL") or _pip_conf_index()
    if mirror:
        if _reachable(mirror):
            return Source("mirror", mirror)
        return Source("none", mirror, [f"the configured package mirror {mirror} is not reachable from this session"])
    if _reachable("https://pypi.org"):
        return Source("online", "https://pypi.org/simple")
    return Source("none", "", ["no wheelhouse in the project, no PIP_INDEX_URL mirror, and pypi.org is not reachable"])


# ------------------------------------------------------------------ wheelhouse validation
def _pins() -> list[tuple[str, str]]:
    out = []
    for line in LOCK.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if "==" in line:
            name, ver = line.split("==", 1)
            out.append((name.split("[", 1)[0].strip(), ver.split(";", 1)[0].strip()))
    return out


def validate_wheelhouse(path: str) -> list[str]:
    """Problems that would make an offline install fail, found before pip runs."""
    try:
        from packaging.tags import sys_tags
        from packaging.utils import canonicalize_name, parse_wheel_filename
    except ImportError:  # pip always vendors packaging
        from pip._vendor.packaging.tags import sys_tags
        from pip._vendor.packaging.utils import canonicalize_name, parse_wheel_filename
    d = Path(path)
    problems: list[str] = []
    sums = d / "SHA256SUMS"
    if sums.exists():
        for line in sums.read_text().splitlines():
            if not line.strip():
                continue
            digest, name = line.split(None, 1)
            name = name.strip().lstrip("*")
            f = d / name
            if not f.exists():
                problems.append(f"{name} is listed in SHA256SUMS but missing (incomplete copy?)")
            elif hashlib.sha256(f.read_bytes()).hexdigest() != digest:
                problems.append(f"{name} does not match its checksum (corrupted transfer?)")
    else:
        problems.append("SHA256SUMS is missing, so the wheelhouse cannot be verified (rebuild it with offline/make_release.sh)")
    supported = set(sys_tags())
    have: dict[str, list[tuple[str, bool]]] = {}
    for w in d.glob("*.whl"):
        try:
            name, ver, _build, tags = parse_wheel_filename(w.name)
        except Exception:  # noqa: BLE001, S112 - not a wheel name: ignore the file
            continue
        have.setdefault(canonicalize_name(name), []).append((str(ver), bool(tags & supported)))
    py = f"{sys.version_info.major}.{sys.version_info.minor}"
    for name, ver in _pins():
        options = have.get(canonicalize_name(name), [])
        if not any(v == ver for v, _ in options):
            problems.append(f"{name}=={ver} is not in the wheelhouse")
        elif not any(v == ver and ok for v, ok in options):
            problems.append(f"{name}=={ver} is there but not for this runtime (Python {py}, {sys.platform}); "
                            "build the wheelhouse with the same Python version as the Workbench runtime")
    return problems


def lock_fingerprint() -> str:
    h = hashlib.sha256(LOCK.read_bytes())
    for p in sorted((ROOT / "backend").rglob("*.py")) + [ROOT / "backend" / "pyproject.toml"]:
        if not {"static", "build", "__pycache__"} & set(p.parts) and not any(x.endswith(".egg-info") for x in p.parts):
            h.update(p.read_bytes())
    return h.hexdigest()[:16]
