#!/usr/bin/env bash
# Build the React frontend into sim/api/static so `ffsim start` can serve it from FastAPI on one port.
# Needs Node 20+ and npm. End users never run this: the built bundle is committed (CI keeps it current).
set -euo pipefail

usage() {
  echo 'Usage: bash scripts/build_frontend.sh [--out DIR] [--skip-install]'
  echo '  --out DIR        write the bundle to DIR (default: <checkout>/sim/api/static)'
  echo '  --skip-install   reuse web/node_modules instead of running `npm ci`'
}

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$ROOT/sim/api/static"
INSTALL=1
while [[ $# -gt 0 ]]; do
  case "$1" in
    --out) [[ $# -ge 2 && -n "$2" ]] || { usage >&2; exit 2; }; OUT="$2"; shift 2 ;;
    --skip-install) INSTALL=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
command -v npm >/dev/null 2>&1 || { echo 'ERROR: npm not found (install Node 20+).' >&2; exit 1; }
mkdir -p "$OUT"
OUT="$(cd -- "$OUT" && pwd)"

cd "$ROOT/web"
if [[ $INSTALL == 1 ]]; then
  npm ci --no-audit --no-fund
fi
# `npm run build` = `tsc -b && vite build`; extra args go to `vite build`. The Cesium asset plugin
# reads the resolved outDir, so Workers/Assets land in $OUT/cesium too.
npm run build -- --outDir "$OUT" --emptyOutDir

# Deterministic provenance stamp (no timestamps, so an unchanged source gives a byte-identical
# bundle and CI commits nothing). `ffsim update`/`doctor` compare web_tree with `git rev-parse HEAD:web`.
WEB_TREE=""
DIRTY=false
if git -C "$ROOT" rev-parse --git-dir >/dev/null 2>&1; then
  WEB_TREE="$(git -C "$ROOT" rev-parse HEAD:web 2>/dev/null || true)"
  if [[ -n "$(git -C "$ROOT" status --porcelain -- web 2>/dev/null)" ]]; then DIRTY=true; fi
fi
printf '{\n  "web_tree": "%s",\n  "dirty": %s\n}\n' "$WEB_TREE" "$DIRTY" > "$OUT/build-info.json"
echo "Frontend built into $OUT (web tree ${WEB_TREE:-unknown}, dirty=$DIRTY)"
