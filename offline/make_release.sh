#!/usr/bin/env bash
# Build the air-gap release of Semantic Forge: ONE archive with the whole AMP project, the
# prebuilt UI and every Python package for the Workbench runtime. Run it on a connected
# Linux x86_64 machine with Python 3.11 and git, from a clean checkout.
#
#   PYTHON=python3.11 offline/make_release.sh            # → dist/semantic-forge-<version>-airgap.tar.gz (+ .zip)
#
# Inside the air gap, nothing needs to be set: the AMP finds the bundled wheelhouse,
# verifies it and installs with --no-index. See docs/airgapped.md.
set -euo pipefail
PY=${PYTHON:-python3.11}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
VERSION=$("$PY" -c "import re;print(re.search(r'__version__ = \"([^\"]+)\"', open('backend/semantic_forge/__init__.py').read())[1])")
COMMIT=$(git rev-parse --short HEAD)
if [ -n "$(git status --porcelain -- backend amp frontend/src .project-metadata.yaml)" ]; then
  echo "error: uncommitted changes in the application; commit them first so the release matches a commit" >&2
  exit 1
fi
NAME="semantic-forge-${VERSION}-airgap"
STAGE=$(mktemp -d)/"$NAME"
mkdir -p "$STAGE" dist

echo "1/4 project files from commit $COMMIT"
git archive HEAD | tar -x -C "$STAGE"
# the release is meant to be pushed to an internal Git server too: keep the wheelhouse tracked there
sed -i '/^wheelhouse\/$/d' "$STAGE/.gitignore"

echo "2/4 wheelhouse for the Workbench runtime"
PYTHON="$PY" bash offline/build_wheelhouse.sh "$STAGE/wheelhouse"

echo "3/4 verify the release can install offline"
"$PY" - "$STAGE" <<'EOF'
import sys, runpy, os
stage = sys.argv[1]
sys.path.insert(0, os.path.join(stage, "amp"))
os.environ["CDSW_PROJECT_DIR"] = stage
from _install_source import detect, validate_wheelhouse
src = detect()
assert src.kind == "wheelhouse", src
problems = validate_wheelhouse(src.where)
if problems:
    print("release is incomplete:\n  - " + "\n  - ".join(problems)); sys.exit(1)
print("   wheelhouse complete for", sys.version.split()[0])
EOF

echo "4/4 manifest and archives"
"$PY" - "$STAGE" "$VERSION" "$COMMIT" <<'EOF'
import hashlib, json, pathlib, platform, sys, datetime
stage, version, commit = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
wheels = sorted(p.name for p in (stage / "wheelhouse").glob("*.whl"))
(stage / "RELEASE.json").write_text(json.dumps({
    "name": "Semantic Forge — AI Data Product Studio", "version": version, "commit": commit,
    "built_at": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
    "python": platform.python_version(), "platform": f"{sys.platform}/{platform.machine()}",
    "wheels": len(wheels), "lock_sha256": hashlib.sha256((stage / "backend/requirements.lock").read_bytes()).hexdigest(),
    "install": "docs/airgapped.md"}, indent=1) + "\n")
EOF
( cd "$STAGE" && find . -type f ! -name SHA256SUMS.release -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS.release )
tar -C "$(dirname "$STAGE")" -czf "dist/$NAME.tar.gz" "$NAME"
( cd "$(dirname "$STAGE")" && rm -f "$ROOT/dist/$NAME.zip" && zip -qr "$ROOT/dist/$NAME.zip" "$NAME" )
( cd "$STAGE/wheelhouse" && rm -f "$ROOT/dist/wheelhouse-$VERSION.zip" && zip -qr "$ROOT/dist/wheelhouse-$VERSION.zip" . )
( cd dist && sha256sum "$NAME.tar.gz" "$NAME.zip" "wheelhouse-$VERSION.zip" > "$NAME.sha256" )
rm -rf "$(dirname "$STAGE")"
echo
echo "Release ready:"
ls -lh "dist/$NAME.tar.gz" "dist/$NAME.zip" "dist/wheelhouse-$VERSION.zip" "dist/$NAME.sha256"
echo "Transfer dist/$NAME.tar.gz (or .zip) and dist/$NAME.sha256 into the air gap, then follow docs/airgapped.md."
