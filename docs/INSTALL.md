# Install and run the simulator on your own computer

One command installs everything the **full** simulator needs (API, Monte Carlo, optimizer, exports
and the analyst workstation UI). **No Node/npm needed**: the web UI ships prebuilt in
`sim/api/static/` and is served by the Python API on a single port.

You need:

* **Python 3.11+** (3.12 recommended) **or** [`uv`](https://docs.astral.sh/uv/) (which fetches
  Python 3.12 for you and installs much faster);
* ~1 GB of disk (checkout + ~450 MB of Python dependencies); network access for the first install.


## Quickest: one line

```bash
curl -fsSL https://emmett-smith.github.io/future-force-sim/install.sh | bash
```

Clones the public repo to `~/future-force-sim` (`FFSIM_DIR` to change), runs `scripts/install.sh --bin-dir ~/.local/bin` (`FFSIM_BIN` to change). Script source: `scripts/remote_install.sh`.

## macOS and Linux

```bash
git clone https://github.com/Emmett-Smith/future-force-sim.git
cd future-force-sim
./scripts/install.sh                 # or: ./scripts/install.sh --bin-dir ~/bin
```

`install.sh` creates `.venv/` inside the checkout (with `uv` if it is on your PATH, otherwise
`python3 -m venv` + `pip`), installs the simulator into it, and writes a small launcher
`~/.local/bin/ffsim`. It never overwrites an existing file and never edits your shell profile; if
`~/.local/bin` is not on your PATH it prints the line to add, e.g.

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc    # macOS (zsh); use ~/.bashrc on Linux
```

Then:

```bash
ffsim doctor          # checks Python, venv, dependencies, UI bundle, port; prints fixes
ffsim                 # = ffsim start: serves http://127.0.0.1:8765/ and opens your browser
```

Prerequisites, if missing:

| | macOS | Ubuntu/Debian |
|---|---|---|
| git | `xcode-select --install` or `brew install git` | `sudo apt install git` |
| Python 3.12 | `brew install python@3.12` | `sudo apt install python3.12 python3.12-venv` |
| uv (optional, faster) | `brew install uv` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |

## Windows

**Recommended: WSL2** (the simulator is developed on macOS/Linux; WSL2 gives you the same tools and
the browser on Windows still opens the app). In PowerShell **as Administrator**:

```powershell
wsl --install -d Ubuntu-24.04
```

Reboot, open **Ubuntu** from the Start menu, create your Linux user, then:

```bash
sudo apt update && sudo apt install -y git python3.12 python3.12-venv

git clone https://github.com/Emmett-Smith/future-force-sim.git ~/future-force-sim
cd ~/future-force-sim
./scripts/install.sh
export PATH="$HOME/.local/bin:$PATH"      # add this line to ~/.bashrc to keep it
ffsim doctor
ffsim --no-browser
```

Open the printed URL (e.g. `http://127.0.0.1:8765/`) in your Windows browser: WSL2 forwards
localhost automatically. Keep the checkout inside the Linux filesystem (`~/...`), not under
`/mnt/c/`, or installs and runs are much slower.

**Native Windows (no WSL)**: install Python 3.12 from https://www.python.org/downloads/ (tick
*Add python.exe to PATH*), Git for Windows and git (`winget install Git.Git GitHub.cli`),
then in PowerShell:

```powershell

git clone https://github.com/Emmett-Smith/future-force-sim.git
cd future-force-sim
powershell -ExecutionPolicy Bypass -File scripts\install.ps1
# writes %USERPROFILE%\.local\bin\ffsim.cmd and prints how to put it on PATH
& "$HOME\.local\bin\ffsim.cmd" doctor
& "$HOME\.local\bin\ffsim.cmd"
```

(On Windows, Ctrl-C in `cmd.exe` may ask "Terminate batch job (Y/N)?": answer `Y`.)

## Using `ffsim`

| Command | What it does |
|---|---|
| `ffsim` / `ffsim start` | creates/updates `.venv` if needed, serves API + UI on the first free port from **8765**, opens the browser. Ctrl-C stops it. |
| `ffsim start --port 8790` | use a specific port (8000 and 5173 are never used: they belong to `make dev`) |
| `ffsim start --scenario notional` | default scenario for the session (`FF_SCENARIO`; default **official**). You can also switch in the UI. |
| `ffsim start --no-browser` | do not open a browser tab (WSL, remote machines) |
| `ffsim start --host 0.0.0.0` | let other machines on your network connect (default: this computer only) |
| `ffsim doctor [--port N]` | check everything and print the fix for each problem |
| `ffsim update` | `git pull --ff-only`, reinstall dependencies, report whether the bundled UI matches the source |
| `ffsim setup --force` | reinstall the venv's dependencies (e.g. after a failed install) |

Without the installed launcher you can run the same thing from the checkout: `./bin/ffsim ...`.
Inside the venv the console script works too: `.venv/bin/ffsim ...`.

Results (Monte Carlo studies, exports) are written inside the checkout (`results/`, `exports/`), as
with `make` targets. The command-line tools in the README (`make mc`, `make optimize`, ...) work in
the same checkout once `.venv` exists.

## Updating

```bash
ffsim update
```

The UI bundle in `sim/api/static/` is rebuilt by GitHub Actions
(`.github/workflows/build-frontend.yml`) after every push to `master` that touches `web/`, and
committed back. If `ffsim update` says the bundled frontend differs from `web/`, the CI build has not
landed yet: run `ffsim update` again in a few minutes.

## Troubleshooting

* **`ffsim: command not found`**: `~/.local/bin` is not on your PATH (see above), or run it by full
  path: `~/.local/bin/ffsim`.
* **Dependency install fails on a very new Python** (e.g. 3.14+ without wheels yet): install Python
  3.12 or `uv`, delete `.venv/`, run `FFSIM_PYTHON=python3.12 ffsim setup --force`.
* **`ffsim` already exists in the bin dir**: the installer refuses to overwrite it. Remove the old
  file yourself, or install elsewhere: `./scripts/install.sh --bin-dir ~/bin`.
* **Moved the checkout?** Delete the old launcher and rerun `./scripts/install.sh` from the new place.
* **Corporate proxy**: set `HTTPS_PROXY` before `install.sh` / `ffsim setup` (pip and uv honor it).
* **Uninstall**: delete `~/.local/bin/ffsim` and the checkout folder (the venv lives inside it).

## For developers (frontend changes)

Day-to-day UI work still uses the dev servers: `make setup && make dev` (API on :8000, Vite on
:5173 with hot reload). To refresh the bundled UI by hand (Node 20+):

```bash
bash scripts/build_frontend.sh      # npm ci + vite build -> sim/api/static (+ build-info.json)
```

The build is deterministic, so an unchanged `web/` produces an identical bundle and CI commits
nothing.
