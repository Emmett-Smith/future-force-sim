#!/usr/bin/env bash
# Install the `ffsim` launcher for this checkout: create .venv, install the simulator, write a shim.
# No Node needed (the frontend is prebuilt in sim/api/static). No shell-profile edits.
set -euo pipefail

usage() {
  echo 'Usage: bash scripts/install.sh [--bin-dir PATH]'
  echo 'Creates the checkout virtualenv (.venv), installs the simulator into it, and writes'
  echo 'PATH/ffsim (default PATH: ~/.local/bin). Then run `ffsim` to start the simulator.'
  echo 'Keep this checkout and Python 3.11+ (or uv) installed. Set FFSIM_PYTHON to pick an interpreter.'
  echo 'Existing files are never overwritten.'
}

BIN_DIR="$HOME/.local/bin"
case $# in
  0) ;;
  1) if [[ "$1" == --help || "$1" == -h ]]; then usage; exit 0; fi; usage >&2; exit 2 ;;
  2) if [[ "$1" != --bin-dir || -z "$2" ]]; then usage >&2; exit 2; fi; BIN_DIR="$2" ;;
  *) usage >&2; exit 2 ;;
esac

FFSIM_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ ! -f "$FFSIM_ROOT/sim/cli.py" || ! -x "$FFSIM_ROOT/bin/ffsim" ]]; then
  echo 'ERROR: Install from a complete future-force-sim checkout (sim/cli.py and bin/ffsim).' >&2
  exit 1
fi

PY=""
for candidate in "${FFSIM_PYTHON:-}" python3.12 python3.13 python3.11 python3; do
  if [[ -n "$candidate" ]] && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
    PY="$candidate"; break
  fi
done
if [[ -z "$PY" ]]; then
  echo 'ERROR: Python 3.11 or newer is required (3.12 recommended). Install it, or set FFSIM_PYTHON.' >&2
  exit 1
fi

# 1. Virtualenv + dependencies (uv if available, else python -m venv + pip). Idempotent.
echo "Setting up $FFSIM_ROOT/.venv ..."
"$FFSIM_ROOT/bin/ffsim" setup

# 2. Shim in BIN_DIR, created exclusively (refuses existing files and broken symlinks).
"$PY" -I - "$FFSIM_ROOT" "$BIN_DIR" <<'PY'
import os
from pathlib import Path
import shlex
import sys

root = Path(sys.argv[1]).resolve()
destination = Path(sys.argv[2]).expanduser().resolve() / "ffsim"
target = root / "bin" / "ffsim"
shim = (
    "#!/bin/sh\n"
    f"# ffsim launcher for the Future Force Simulator checkout at {root}\n"
    "# Written by scripts/install.sh; delete this file to uninstall.\n"
    f"[ -x {shlex.quote(str(target))} ] || "
    "{ echo 'ERROR: future-force-sim checkout moved or was removed; rerun scripts/install.sh.' >&2; exit 1; }\n"
    f"exec {shlex.quote(str(target))} \"$@\"\n"
)
try:
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o755)
except FileExistsError:
    try:
        same = destination.read_text(encoding="utf-8") == shim
    except OSError:
        same = False
    if same:
        print(f"{destination} already installed for this checkout (unchanged).")
    else:
        sys.exit(
            f"ERROR: {destination} already exists and was not written by this installer for this checkout.\n"
            f"       Not overwriting it. Remove it yourself, or choose another directory:\n"
            f"       bash {shlex.quote(str(root / 'scripts' / 'install.sh'))} --bin-dir DIR\n"
            f"       (You can also run the launcher directly: {shlex.quote(str(target))})"
        )
except OSError as exc:
    sys.exit(f"ERROR: Could not install launcher: {exc}")
else:
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(shim)
    print(f"Installed {destination}")

q = shlex.quote(str(destination))
print()
print("Next steps:")
print(f"  {q} doctor     # check the setup")
print(f"  {q}            # start the simulator (opens http://127.0.0.1:8765/ ; Ctrl-C stops)")
print(f"  {q} update     # later: pull the latest code and dependencies")
on_path = str(destination.parent) in [os.path.realpath(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p]
if not on_path:
    print()
    print(f"To use 'ffsim' by name, add {destination.parent} to your PATH, e.g. in ~/.zshrc or ~/.bashrc:")
    print(f"  export PATH={shlex.quote(str(destination.parent))}:\"$PATH\"")
PY
