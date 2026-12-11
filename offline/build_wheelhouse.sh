#!/usr/bin/env bash
# Build an offline wheelhouse on a machine WITH internet access, for an air-gapped install.
# Usage: offline/build_wheelhouse.sh [output-dir] [python-version] [platform]
# Match the Workbench runtime: e.g. 3.11 and manylinux2014_x86_64.
set -euo pipefail
OUT=${1:-wheelhouse}
PYV=${2:-3.11}
PLAT=${3:-manylinux2014_x86_64}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$OUT"
python -m pip download --dest "$OUT" --only-binary=:all: --python-version "$PYV" --platform "$PLAT" \
  --platform manylinux_2_17_x86_64 --platform manylinux_2_28_x86_64 --platform any \
  -r "$ROOT/backend/requirements.lock"
python -m pip download --dest "$OUT" setuptools wheel
python -m pip wheel --no-deps --wheel-dir "$OUT" "$ROOT/backend"
( cd "$OUT" && sha256sum * > SHA256SUMS )
echo "Wheelhouse ready in $OUT ($(ls "$OUT" | wc -l) files). Copy it into the project and set SF_PIP_FIND_LINKS to its path."
