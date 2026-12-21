# Run the simulator on your own computer

The viewer shows saved results. To build designs, run Monte Carlo studies and use every panel, run the
**full simulator locally**: one install, one command, no Node needed. You need git and Python 3.11+ (or `uv`).

## macOS / Linux

**One line (macOS / Linux / WSL):**

```bash
curl -fsSL https://emmett-smith.github.io/future-force-sim/install.sh | bash
```

It clones the public repo to `~/future-force-sim` (override with `FFSIM_DIR=...`), creates a Python environment,
and puts the `ffsim` command in `~/.local/bin` (never overwriting files or editing your shell settings). Then run
`~/.local/bin/ffsim`. Or do it by hand:

```bash
git clone https://github.com/Emmett-Smith/future-force-sim.git
cd future-force-sim
./scripts/install.sh
~/.local/bin/ffsim
```

Your browser opens `http://127.0.0.1:8765/` with the official scenario loaded. Press **Ctrl-C** in the
terminal to stop.

## Windows

Use WSL2 (`wsl --install -d Ubuntu-24.04` in an Administrator PowerShell, reboot, open Ubuntu), then:

```bash
sudo apt update && sudo apt install -y git python3.12 python3.12-venv
git clone https://github.com/Emmett-Smith/future-force-sim.git ~/future-force-sim
cd ~/future-force-sim
./scripts/install.sh
~/.local/bin/ffsim --no-browser
```

and open the printed URL in your Windows browser. (Native PowerShell alternative:
`powershell -ExecutionPolicy Bypass -File scripts\install.ps1`, see docs/INSTALL.md.)

## Everyday commands

```bash
ffsim                          # start (official scenario, first free port from 8765)
ffsim --scenario notional      # start with the notional scenario
ffsim --port 8790 --no-browser # fixed port, no browser tab
ffsim doctor                   # something wrong? this checks everything and prints fixes
ffsim update                   # get the latest version
```

(`ffsim` works by name once `~/.local/bin` is on your PATH; the installer prints the line to add.)
Full guide and troubleshooting: `docs/INSTALL.md` in the repo.
