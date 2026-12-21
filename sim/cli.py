"""``ffsim``: one-command local launcher for the Future Force Simulator (API + prebuilt UI, one port).

    ffsim                      same as ``ffsim start``
    ffsim start [--port N] [--no-browser] [--scenario official|notional] [--host H]
    ffsim setup [--force]      create .venv in the checkout and install dependencies
    ffsim doctor [--port N]    check Python, venv, dependencies, frontend bundle, port, optional tools
    ffsim update               git pull --ff-only, reinstall dependencies, check the frontend bundle

Standard library only, and safe to run with any Python >= 3.11: it is imported by the installed shim
(scripts/install.sh -> bin/ffsim) *before* the checkout's virtualenv exists, bootstraps that venv
(``uv`` if available, else ``python -m venv`` + pip), then runs uvicorn from the venv. The same
module is also exposed as the ``ffsim`` console script inside the venv ([project.scripts]).

Ports 8000 and 5173 are never chosen (they belong to ``make dev``: uvicorn + Vite); the first free
port from 8765 is used unless ``--port`` is given.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = Path(os.environ.get("FFSIM_VENV") or ROOT / ".venv")
STATIC = ROOT / "sim" / "api" / "static"
STAMP_NAME = ".ffsim-stamp"
INSTALL_SPEC = ".[export]"  # full simulator incl. DSM .xlsx / CONOPS .pptx exports; not dev/llm
DEFAULT_PORT = 8765
RESERVED_PORTS = frozenset({8000, 5173})  # `make dev` API + Vite; never auto-picked or accepted
MIN_PY = (3, 11)
UV_PYTHON = "3.12"  # what the project is developed and tested on
SCENARIOS = ("official", "notional")
# Imported by the venv check: the heavy dependencies plus the app itself.
IMPORT_CHECK = ("import fastapi, uvicorn, numpy, scipy, pandas, pyarrow, duckdb, shapely, networkx, "
                "pydantic, yaml, matplotlib; import sim.api.app")
WINDOWS = os.name == "nt"


# ---------------------------------------------------------------- small helpers
def _say(msg: str = "") -> None:
    print(msg, flush=True)


def _err(msg: str) -> None:
    print(f"ffsim: {msg}", file=sys.stderr, flush=True)


def venv_python(venv: Path = VENV) -> Path:
    return venv / ("Scripts/python.exe" if WINDOWS else "bin/python")


def _py_version(python: str | Path) -> tuple[int, int] | None:
    try:
        out = subprocess.run([str(python), "-c", "import sys; print(*sys.version_info[:2])"],
                             capture_output=True, text=True, timeout=30)
        major, minor = out.stdout.split()
        return int(major), int(minor)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _stamp_value() -> str:
    h = hashlib.sha256((ROOT / "pyproject.toml").read_bytes())
    h.update(INSTALL_SPEC.encode())
    return h.hexdigest()


def _stamp_path() -> Path:
    return VENV / STAMP_NAME


def _stamp_current() -> bool:
    try:
        return _stamp_path().read_text().strip() == _stamp_value()
    except OSError:
        return False


def _imports_ok(timeout: float = 180) -> tuple[bool, str]:
    py = venv_python()
    if not py.exists():
        return False, f"no virtualenv at {VENV}"
    try:
        r = subprocess.run([str(py), "-c", IMPORT_CHECK], cwd=ROOT, capture_output=True, text=True,
                           timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
    if r.returncode == 0:
        return True, ""
    lines = [ln for ln in (r.stderr or r.stdout).strip().splitlines() if ln.strip()]
    return False, lines[-1] if lines else f"exit {r.returncode}"


def _run(cmd: list[str], **kw) -> int:
    _say("  $ " + " ".join(str(c) for c in cmd))
    try:
        return subprocess.run([str(c) for c in cmd], cwd=ROOT, **kw).returncode
    except OSError as e:
        _err(f"could not run {cmd[0]}: {e}")
        return 127


def _base_python() -> str | None:
    """Interpreter for a pip-created venv: FFSIM_PYTHON, else 3.12/3.13/3.11 on PATH, else this one."""
    if os.environ.get("FFSIM_PYTHON"):
        return os.environ["FFSIM_PYTHON"]
    names = (["py"] if WINDOWS else []) + ["python3.12", "python3.13", "python3.11"]
    for name in names:
        exe = shutil.which(name)
        if not exe:
            continue
        if name == "py":  # Windows launcher: ask it for a suitable version
            for v in ("3.12", "3.13", "3.11"):
                r = subprocess.run([exe, f"-{v}", "-c", "import sys; print(sys.executable)"],
                                   capture_output=True, text=True)
                if r.returncode == 0 and r.stdout.strip():
                    return r.stdout.strip()
            continue
        return exe
    if sys.version_info[:2] >= MIN_PY:
        if sys.version_info[:2] > (3, 13):
            _say(f"  note: using Python {sys.version_info[0]}.{sys.version_info[1]}; if a dependency has no "
                 "wheel for it yet, install Python 3.12 (or uv) and run `ffsim setup --force`.")
        return sys.executable
    return None


# ---------------------------------------------------------------- environment
def ensure_env(force: bool = False, quiet: bool = False) -> bool:
    """Create the checkout's venv if missing and install the project into it if needed."""
    py = venv_python()
    uv = shutil.which("uv")
    created = False
    if not py.exists():
        _say(f"Creating virtualenv {VENV} ...")
        if uv:
            rc = _run([uv, "venv", "--python", os.environ.get("FFSIM_PYTHON") or UV_PYTHON, str(VENV)])
        else:
            base = _base_python()
            if base is None:
                _err("Python 3.11+ not found. Install Python 3.12 (python.org or your package manager) or "
                     "uv (https://docs.astral.sh/uv/), or set FFSIM_PYTHON=/path/to/python3.12.")
                return False
            rc = _run([base, "-m", "venv", str(VENV)])
        if rc != 0 or not py.exists():
            _err(f"could not create the virtualenv at {VENV}.")
            return False
        created = True

    if not force and not created:
        if _stamp_current():
            return True
        ok, _ = _imports_ok()  # existing dev venv without a stamp: adopt it if it already works
        if ok:
            with contextlib.suppress(OSError):
                _stamp_path().write_text(_stamp_value() + "\n")
            return True

    _say("Installing the simulator and its dependencies (the first install takes a few minutes) ...")
    if uv:
        rc = _run([uv, "pip", "install", "--python", str(py), "-e", INSTALL_SPEC])
    else:
        if created:
            _run([py, "-m", "pip", "install", "--quiet", "--upgrade", "pip"])
        rc = _run([py, "-m", "pip", "install", "-e", INSTALL_SPEC])
    if rc != 0:
        _err("dependency install failed (see the output above). Check your network/proxy, then run "
             "`ffsim setup --force`.")
        return False
    ok, why = _imports_ok()
    if not ok:
        _err(f"installed, but the simulator does not import: {why}")
        return False
    _stamp_path().write_text(_stamp_value() + "\n")
    if not quiet:
        _say(f"Environment ready: {VENV}")
    return True


# ---------------------------------------------------------------- frontend bundle status
def _git(*args: str) -> str | None:
    if not (ROOT / ".git").exists() or not shutil.which("git"):
        return None
    try:
        r = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def frontend_status() -> tuple[str, str]:
    """('missing'|'current'|'stale'|'unknown', human message)."""
    if not (STATIC / "index.html").is_file():
        return "missing", f"no prebuilt frontend in {STATIC}"
    try:
        info = json.loads((STATIC / "build-info.json").read_text())
    except (OSError, ValueError):
        info = {}
    built = info.get("web_tree") or ""
    head = _git("rev-parse", "HEAD:web")
    if not built or not head:
        return "unknown", "prebuilt frontend present (cannot compare it with web/ source)"
    if built == head:
        return "current", "prebuilt frontend matches web/ at HEAD"
    return "stale", ("prebuilt frontend differs from web/ at HEAD (CI rebuilds it after each push to "
                     "master: run `ffsim update` again later, or `bash scripts/build_frontend.sh` with Node)")


# ---------------------------------------------------------------- ports
def port_free(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        if s.connect_ex(("127.0.0.1", port)) == 0:
            return False  # something is listening (on loopback or on all interfaces)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if not WINDOWS:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # as uvicorn does
        try:
            s.bind((host, port))
        except OSError:
            return False
    return True


def pick_port(host: str = "127.0.0.1", start: int = DEFAULT_PORT, tries: int = 200) -> int | None:
    for p in range(start, start + tries):
        if p not in RESERVED_PORTS and port_free(p, host):
            return p
    return None


# ---------------------------------------------------------------- commands
def cmd_setup(a: argparse.Namespace) -> int:
    return 0 if ensure_env(force=a.force) else 1


def cmd_start(a: argparse.Namespace) -> int:
    if not a.no_setup and not ensure_env():
        return 1
    py = venv_python()
    if not py.exists():
        _err(f"no virtualenv at {VENV}; run `ffsim setup`.")
        return 1
    state, msg = frontend_status()
    if state == "missing":
        _say(f"WARNING: {msg}; serving the API only. Run `ffsim update` (or "
             "`bash scripts/build_frontend.sh` with Node 20+) to get the UI.")
    elif state == "stale":
        _say(f"note: {msg}")

    if a.port is not None:
        if a.port in RESERVED_PORTS:
            _err(f"port {a.port} is reserved for `make dev` (8000 API, 5173 Vite); choose another --port.")
            return 2
        if not port_free(a.port, a.host):
            _err(f"port {a.port} is in use; choose another --port or omit it to pick a free one.")
            return 1
        port = a.port
    else:
        found = pick_port(a.host)
        if found is None:
            _err(f"no free port found from {DEFAULT_PORT}; pass --port N.")
            return 1
        port = found

    env = dict(os.environ, FF_SCENARIO=a.scenario, PYTHONUNBUFFERED="1")
    cmd = [str(py), "-m", "uvicorn", "sim.api.app:app", "--host", a.host, "--port", str(port)]
    if not a.verbose:
        cmd += ["--log-level", "warning"]
    shown_host = "127.0.0.1" if a.host in ("0.0.0.0", "::") else a.host
    url = f"http://{shown_host}:{port}/"
    _say(f"Starting Future Force Simulator (scenario: {a.scenario}) on {url} ...")
    proc = subprocess.Popen(cmd, cwd=ROOT, env=env)

    def _on_term(signum, frame):  # `kill <pid>` should not orphan uvicorn
        raise KeyboardInterrupt

    if not WINDOWS:
        signal.signal(signal.SIGTERM, _on_term)
        signal.signal(signal.SIGHUP, _on_term)

    def _announce() -> None:
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline and proc.poll() is None:
            try:
                with urllib.request.urlopen(url + "api/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except OSError:
                time.sleep(0.5)
        else:
            return
        _say("")
        _say(f"  Future Force Simulator is running:  {url}")
        _say(f"  Scenario: {a.scenario}    Stop: Ctrl-C")
        _say("")
        if not a.no_browser:
            with contextlib.suppress(Exception):
                import webbrowser

                webbrowser.open(url)

    threading.Thread(target=_announce, daemon=True).start()
    try:
        rc = proc.wait()
        if rc != 0:
            _err(f"server exited with status {rc}.")
        return rc
    except KeyboardInterrupt:
        _say("\nStopping ...")
        try:
            # Ctrl-C in a terminal already reached uvicorn (same process group / console): give it a
            # moment to shut down gracefully. A `kill` of this launcher did not, so forward SIGINT.
            try:
                proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(OSError):
                    if WINDOWS:
                        proc.terminate()
                    else:
                        proc.send_signal(signal.SIGINT)
            proc.wait(timeout=10)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        _say("Stopped.")
        return 0


def cmd_doctor(a: argparse.Namespace) -> int:
    fails = 0
    warns = 0

    def ok(msg: str) -> None:
        _say(f"  [ok]   {msg}")

    def warn(msg: str, fix: str = "") -> None:
        nonlocal warns
        warns += 1
        _say(f"  [warn] {msg}" + (f"\n         fix: {fix}" if fix else ""))

    def fail(msg: str, fix: str) -> None:
        nonlocal fails
        fails += 1
        _say(f"  [FAIL] {msg}\n         fix: {fix}")

    _say(f"ffsim doctor  (checkout: {ROOT})")
    v = sys.version_info
    if v[:2] >= MIN_PY:
        ok(f"launcher Python {v[0]}.{v[1]}.{v[2]} ({sys.executable})")
    else:
        fail(f"launcher Python {v[0]}.{v[1]} is older than 3.11", "install Python 3.12 and reinstall the launcher")

    missing = [p for p in ("pyproject.toml", "sim/api/app.py", "scenario", "data") if not (ROOT / p).exists()]
    if missing:
        fail(f"checkout incomplete (missing: {', '.join(missing)})",
             "re-clone: gh repo clone Emmett-Smith/future-force-sim")
    else:
        ok("checkout complete (sim/, scenario/, data/)")

    py = venv_python()
    if not py.exists():
        fail(f"no virtualenv at {VENV}", "ffsim setup")
    else:
        pv = _py_version(py)
        if pv is None:
            fail(f"virtualenv Python at {py} does not run", f"delete {VENV} and run `ffsim setup`")
        else:
            (ok if pv >= MIN_PY else warn)(f"virtualenv {VENV} (Python {pv[0]}.{pv[1]})")
            good, why = _imports_ok()
            if good:
                ok("dependencies importable (fastapi, uvicorn, numpy, pandas, duckdb, ... and sim.api.app)")
            else:
                fail(f"dependencies not importable: {why}", "ffsim setup --force")
            if good and not _stamp_current():
                warn("dependencies were installed for an older pyproject.toml", "ffsim setup --force")

    state, msg = frontend_status()
    if state == "missing":
        fail(msg, "ffsim update  (or, with Node 20+: bash scripts/build_frontend.sh)")
    elif state == "stale":
        warn(msg)
    else:
        ok(msg)

    host = "127.0.0.1"
    if a.port is not None:
        if a.port in RESERVED_PORTS:
            fail(f"port {a.port} is reserved for `make dev`", "use another --port")
        elif port_free(a.port, host):
            ok(f"port {a.port} is free")
        else:
            fail(f"port {a.port} is in use", "pick another --port (or omit it to auto-pick)")
    else:
        p = pick_port(host)
        if p is None:
            fail(f"no free port from {DEFAULT_PORT}", "free a port or pass --port N")
        else:
            ok(f"`ffsim start` would use port {p}" + ("" if p == DEFAULT_PORT else f" ({DEFAULT_PORT} is busy)"))

    tools = (("uv", "faster installs: https://docs.astral.sh/uv/getting-started/installation/"),
             ("git", "needed for `ffsim update`"),
             ("gh", "GitHub CLI, to clone the private repo: https://cli.github.com/"),
             ("pdftoppm", "only for scripts/ingest_scenario.py render (poppler: brew/apt install poppler)"),
             ("npm", "only to rebuild the frontend yourself (Node 20+)"))
    for name, why in tools:
        exe = shutil.which(name)
        if exe:
            ok(f"optional: {name} ({exe})")
        else:
            _say(f"  [--]   optional: {name} not found; {why}")

    _say("")
    if fails:
        _say(f"{fails} problem(s) found; apply the fixes above, then run `ffsim doctor` again.")
        return 1
    _say("All required checks passed" + (f" ({warns} warning(s))." if warns else ".") + "  Run: ffsim start")
    return 0


def cmd_update(a: argparse.Namespace) -> int:
    rc = 0
    if _git("rev-parse", "--git-dir") is None:
        _say("Not a git checkout (or git missing): skipping `git pull`.")
    else:
        _say("Updating the checkout ...")
        if _run(["git", "-C", str(ROOT), "pull", "--ff-only"]) != 0:
            _err("`git pull --ff-only` failed (local commits or changes?). Resolve with git, then rerun.")
            rc = 1
    if not ensure_env(force=True):
        return 1
    state, msg = frontend_status()
    _say(f"Frontend: {msg}")
    return rc if state != "missing" else 1


# ---------------------------------------------------------------- entry point
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ffsim", description="Future Force Simulator local launcher "
                                "(API + UI on one port). With no command, runs `start`.")
    sub = p.add_subparsers(dest="command", metavar="{start,setup,doctor,update}")

    s = sub.add_parser("start", help="set up if needed, serve the simulator, open the browser")
    s.add_argument("--port", type=int, default=None, help=f"port (default: first free from {DEFAULT_PORT})")
    s.add_argument("--host", default="127.0.0.1",
                   help="bind address (default 127.0.0.1; 0.0.0.0 exposes it to your network)")
    s.add_argument("--scenario", choices=SCENARIOS, default="official", help="default scenario (FF_SCENARIO)")
    s.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    s.add_argument("--no-setup", action="store_true", help="skip the venv/dependency check")
    s.add_argument("--verbose", action="store_true", help="show uvicorn's request log")
    s.set_defaults(func=cmd_start)

    st = sub.add_parser("setup", help="create .venv and install dependencies")
    st.add_argument("--force", action="store_true", help="reinstall even if up to date")
    st.set_defaults(func=cmd_setup)

    d = sub.add_parser("doctor", help="check the installation and print fixes")
    d.add_argument("--port", type=int, default=None, help="also check that this port is free")
    d.set_defaults(func=cmd_doctor)

    u = sub.add_parser("update", help="git pull --ff-only, reinstall dependencies, check the frontend")
    u.set_defaults(func=cmd_update)
    return p


def main(argv: list[str] | None = None) -> int:
    if sys.version_info[:2] < MIN_PY:
        _err("Python 3.11 or newer is required.")
        return 1
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or (args[0].startswith("-") and args[0] not in ("-h", "--help")):
        args.insert(0, "start")
    ns = build_parser().parse_args(args)
    try:
        return int(ns.func(ns) or 0)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
