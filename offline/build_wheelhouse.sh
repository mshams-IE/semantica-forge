#!/usr/bin/env bash
# Build an offline wheelhouse on a machine WITH internet access, for an air-gapped install.
#
# Run it with the same Python minor version and platform as the target runtime
# (Cloudera AI Workbench: Python 3.11 on Linux x86_64). A few dependencies ship only as
# source (for example pure-sasl), so the wheelhouse is built with `pip wheel`, which builds
# those into wheels here and downloads binary wheels for everything else.
#
# Usage: PYTHON=python3.11 offline/build_wheelhouse.sh [output-dir]
set -euo pipefail
OUT=${1:-wheelhouse}
PY=${PYTHON:-python3.11}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
"$PY" - <<'EOF'
import platform, sys
if sys.version_info[:2] != (3, 11) or platform.machine() != "x86_64" or sys.platform != "linux":
    print(f"warning: building with Python {sys.version.split()[0]} on {sys.platform}/{platform.machine()}; "
          "the Workbench runtime is Python 3.11 on linux/x86_64", file=sys.stderr)
EOF
mkdir -p "$OUT"
"$PY" -m pip wheel --wheel-dir "$OUT" --prefer-binary -r "$ROOT/backend/requirements.lock"
"$PY" -m pip wheel --wheel-dir "$OUT" --no-deps "$ROOT/backend"
"$PY" -m pip download --dest "$OUT" --only-binary=:all: setuptools wheel
( cd "$OUT" && rm -f SHA256SUMS && sha256sum -- * > SHA256SUMS )
echo "Wheelhouse ready in $OUT ($(ls "$OUT" | wc -l) files). Copy it into the project and set SF_PIP_FIND_LINKS to its path."
