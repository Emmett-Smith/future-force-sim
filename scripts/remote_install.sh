#!/usr/bin/env bash
# One-line installer for the Future Force simulator (public repo). Served from the GitHub Pages site:
#   curl -fsSL https://emmett-smith.github.io/future-force-sim/install.sh | bash
# Options via env: FFSIM_DIR (checkout location, default ~/future-force-sim), FFSIM_BIN (default ~/.local/bin),
# FFSIM_REF (branch/tag, default master). Never overwrites files; never edits shell profiles.
set -euo pipefail
REPO="https://github.com/Emmett-Smith/future-force-sim.git"
DIR="${FFSIM_DIR:-$HOME/future-force-sim}"
BIN="${FFSIM_BIN:-$HOME/.local/bin}"
REF="${FFSIM_REF:-master}"
command -v git >/dev/null 2>&1 || { echo "ffsim install: git is required (macOS: xcode-select --install; Debian/Ubuntu: sudo apt install git)"; exit 1; }
if [ -d "$DIR/.git" ]; then
  echo "ffsim install: updating existing checkout in $DIR"
  git -C "$DIR" pull --ff-only
elif [ -e "$DIR" ]; then
  echo "ffsim install: $DIR exists and is not a git checkout; set FFSIM_DIR to another folder"; exit 1
else
  echo "ffsim install: cloning into $DIR"
  git clone --depth 1 --branch "$REF" "$REPO" "$DIR"
fi
exec "$DIR/scripts/install.sh" --bin-dir "$BIN"
