#!/usr/bin/env bash
# Build the read-only GitHub Pages viewer (https://emmett-smith.github.io/future-force-sim/) into web/dist-viewer:
#   1. scripts/export_static.py: every GET the viewer needs, from the committed results snapshot, plus
#      precomputed replays (deterministic engine, fixed seed) -> web/.viewer-data
#   2. vite build with VITE_VIEWER=1 and base /future-force-sim/ -> web/dist-viewer
#   3. data/, install.sh (= scripts/remote_install.sh), NOTICE.md, 404.html (= index.html), .nojekyll
# Used by .github/workflows/pages.yml and for local checks. Separate from scripts/build_frontend.sh
# (the normal single-port bundle committed to sim/api/static), which this never touches.
set -euo pipefail

usage() {
  echo 'Usage: bash scripts/build_viewer.sh [--skip-export] [--skip-install] [--python PY] [-- export_static.py args]'
  echo '  --skip-export    reuse web/.viewer-data from a previous run'
  echo '  --skip-install   reuse web/node_modules instead of running `npm ci`'
  echo '  --python PY      Python interpreter (default: .venv/bin/python if present, else python3)'
}

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
EXPORT=1
INSTALL=1
PY=""
EXTRA=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-export) EXPORT=0; shift ;;
    --skip-install) INSTALL=0; shift ;;
    --python) [[ $# -ge 2 ]] || { usage >&2; exit 2; }; PY="$2"; shift 2 ;;
    --) shift; EXTRA=("$@"); break ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
if [[ -z "$PY" ]]; then
  if [[ -x "$ROOT/.venv/bin/python" ]]; then PY="$ROOT/.venv/bin/python"; else PY="python3"; fi
fi

DATA="$ROOT/web/.viewer-data"
OUT="$ROOT/web/dist-viewer"

if [[ $EXPORT == 1 ]]; then
  "$PY" "$ROOT/scripts/export_static.py" --out "$DATA" ${EXTRA[@]+"${EXTRA[@]}"}
fi
[[ -f "$DATA/api/health/index.json" ]] || { echo "ERROR: $DATA has no export (run without --skip-export)" >&2; exit 1; }

cd "$ROOT/web"
if [[ $INSTALL == 1 ]]; then
  npm ci --no-audit --no-fund
fi
npm run build:viewer

rm -rf "$OUT/data"
cp -R "$DATA" "$OUT/data"
cp "$ROOT/scripts/remote_install.sh" "$OUT/install.sh"
cp "$ROOT/NOTICE.md" "$OUT/NOTICE.md"
cp "$OUT/index.html" "$OUT/404.html"   # deep links / unknown paths fall back to the app
touch "$OUT/.nojekyll"
echo "Viewer built into $OUT ($(du -sh "$OUT" | cut -f1)); serve it under /future-force-sim/ to test."
