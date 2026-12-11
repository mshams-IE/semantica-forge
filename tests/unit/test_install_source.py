"""AMP package-source detection and offline wheelhouse validation (air-gapped installs)."""
from __future__ import annotations

import hashlib
import importlib
import sys
import zipfile
from pathlib import Path

import pytest

AMP = Path(__file__).resolve().parents[2] / "amp"


@pytest.fixture
def src(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(AMP))
    mod = importlib.import_module("_install_source")
    monkeypatch.setenv("CDSW_PROJECT_DIR", str(tmp_path))
    for k in ("SF_PIP_FIND_LINKS", "PIP_INDEX_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(mod, "_pip_conf_index", lambda: None)
    monkeypatch.setattr(mod, "_reachable", lambda url, timeout=4.0: False)
    lock = tmp_path / "requirements.lock"
    lock.write_text("demo-pkg==1.0\n")
    monkeypatch.setattr(mod, "LOCK", lock)
    return mod


def wheelhouse(d: Path, files: dict[str, bytes]) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    for n, b in files.items():
        (d / n).write_bytes(b)
    (d / "SHA256SUMS").write_text("".join(f"{hashlib.sha256(b).hexdigest()}  {n}\n" for n, b in files.items()))
    return d


WHEEL = "demo_pkg-1.0-py3-none-any.whl"


def test_nothing_available_is_reported_not_waited_for(src):
    s = src.detect()
    assert s.kind == "none" and "pypi.org is not reachable" in s.notes[0]


def test_bundled_wheelhouse_is_found_without_settings_and_validates(src, tmp_path):
    wheelhouse(tmp_path / "wheelhouse", {WHEEL: b"x"})
    s = src.detect()
    assert s.kind == "wheelhouse" and s.where.endswith("wheelhouse")
    assert src.validate_wheelhouse(s.where) == []


def test_uploaded_zip_is_extracted_once(src, tmp_path):
    staging = wheelhouse(tmp_path / "staging", {WHEEL: b"x"})
    with zipfile.ZipFile(tmp_path / "wheelhouse-0.1.0.zip", "w") as z:
        for f in staging.iterdir():
            z.write(f, f.name)
    import shutil
    shutil.rmtree(staging)
    s = src.detect()
    assert s.kind == "wheelhouse" and (tmp_path / "wheelhouse" / WHEEL).exists()
    assert src.detect().where == s.where           # second call reuses the extraction


def test_zip_slip_is_refused(src, tmp_path):
    with zipfile.ZipFile(tmp_path / "wheelhouse-evil.zip", "w") as z:
        z.writestr("../escape.whl", b"x")
    with pytest.raises(ValueError, match="unsafe"):
        src.detect()


def test_corrupt_missing_and_wrong_platform_wheels_are_named(src, tmp_path):
    d = wheelhouse(tmp_path / "wheelhouse", {WHEEL: b"x"})
    (d / WHEEL).write_bytes(b"tampered")
    assert any("checksum" in p for p in src.validate_wheelhouse(str(d)))
    (d / WHEEL).unlink()
    probs = src.validate_wheelhouse(str(d))
    assert any("missing" in p for p in probs) and any("demo-pkg==1.0 is not in the wheelhouse" in p for p in probs)
    other = "demo_pkg-1.0-cp27-cp27m-win32.whl"
    wheelhouse(d, {other: b"y"})
    assert any("not for this runtime" in p for p in src.validate_wheelhouse(str(d)))


def test_explicit_setting_wins_and_mirror_is_checked(src, tmp_path, monkeypatch):
    elsewhere = wheelhouse(tmp_path / "shared" / "wh", {WHEEL: b"x"})
    wheelhouse(tmp_path / "wheelhouse", {WHEEL: b"x"})
    monkeypatch.setenv("SF_PIP_FIND_LINKS", str(elsewhere))
    assert src.detect().where == str(elsewhere)
    monkeypatch.delenv("SF_PIP_FIND_LINKS")
    import shutil
    shutil.rmtree(tmp_path / "wheelhouse")
    monkeypatch.setenv("PIP_INDEX_URL", "https://nexus.internal/simple")
    s = src.detect()
    assert s.kind == "none" and "not reachable" in s.notes[0]
    monkeypatch.setattr(src, "_reachable", lambda url, timeout=4.0: True)
    assert src.detect().kind == "mirror"


def test_real_lock_pins_are_parsed():
    sys.path.insert(0, str(AMP))
    mod = importlib.import_module("_install_source")
    pins = dict(mod._pins())
    assert pins["helios-semantic"] == "0.3.0" and len(pins) > 50
