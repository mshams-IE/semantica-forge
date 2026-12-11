#!/usr/bin/env bash
# Install Semantic Forge from a local wheelhouse with no network access.
set -euo pipefail
WH=${1:?usage: install_offline.sh <wheelhouse-dir>}
( cd "$WH" && sha256sum -c SHA256SUMS --quiet )
python -m pip install --no-index --find-links "$WH" -r "$(dirname "$0")/../backend/requirements.lock"
python -m pip install --no-index --find-links "$WH" --no-deps semantic-forge
python -c "import semantic_forge, helios_semantic; print('offline install ok', semantic_forge.__version__)"
