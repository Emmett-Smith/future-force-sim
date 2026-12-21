# Native Windows install of the `ffsim` launcher (WSL2 + scripts/install.sh is the recommended path;
# see docs/INSTALL.md). Creates .venv, installs the simulator, writes BIN_DIR\ffsim.cmd.
# Never overwrites existing files and never edits PATH or your profile.
#
#   powershell -ExecutionPolicy Bypass -File scripts\install.ps1 [-BinDir C:\path\to\bin]
param(
    [string]$BinDir = (Join-Path $HOME ".local\bin")
)
$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (-not (Test-Path (Join-Path $Root "sim\cli.py"))) {
    Write-Error "Install from a complete future-force-sim checkout (sim\cli.py missing)."
    exit 1
}

# Python 3.11+ to bootstrap with: FFSIM_PYTHON, else the py launcher (3.12/3.13/3.11), else python.
$Py = $null
$Candidates = @()
if ($env:FFSIM_PYTHON) { $Candidates += ,@($env:FFSIM_PYTHON) }
if (Get-Command py -ErrorAction SilentlyContinue) {
    $Candidates += ,@("py", "-3.12"); $Candidates += ,@("py", "-3.13"); $Candidates += ,@("py", "-3.11")
}
if (Get-Command python -ErrorAction SilentlyContinue) { $Candidates += ,@("python") }
foreach ($c in $Candidates) {
    $exe = $c[0]; $pre = @($c | Select-Object -Skip 1)
    try {
        & $exe @pre -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>$null
        if ($LASTEXITCODE -eq 0) { $Py = $c; break }
    } catch { }
}
if (-not $Py) {
    Write-Error "Python 3.11+ not found. Install Python 3.12 from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), or set FFSIM_PYTHON."
    exit 1
}

# The launcher's own bootstrap (uv if on PATH, else python -m venv + pip install -e .[export]).
$Program = "import sys; sys.path.insert(0, sys.argv.pop(1)); from sim.cli import main; sys.exit(main())"
$exe = $Py[0]; $pre = @($Py | Select-Object -Skip 1)
Write-Host "Setting up $Root\.venv ..."
& $exe @pre -I -c $Program $Root setup
if ($LASTEXITCODE -ne 0) { Write-Error "Setup failed (see above)."; exit 1 }

# ffsim.cmd runs sim\cli.py with the checkout's venv Python.
$VenvPy = Join-Path $Root ".venv\Scripts\python.exe"
$Shim = @"
@echo off
rem ffsim launcher for the Future Force Simulator checkout at $Root
rem Written by scripts\install.ps1; delete this file to uninstall.
if not exist "$VenvPy" (
  echo ERROR: future-force-sim checkout or its .venv is missing; rerun scripts\install.ps1. 1>&2
  exit /b 1
)
"$VenvPy" -I -c "$Program" "$Root" %*
"@
$Shim = $Shim -replace "`r?`n", "`r`n"

New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$Dest = Join-Path (Resolve-Path $BinDir).Path "ffsim.cmd"
try {
    $stream = [System.IO.File]::Open($Dest, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write)
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($Shim)  # no BOM: cmd.exe would choke on one
    $stream.Write($bytes, 0, $bytes.Length)
    $stream.Close()
    Write-Host "Installed $Dest"
} catch [System.IO.IOException] {
    if ((Test-Path $Dest) -and ((Get-Content -Raw $Dest) -eq $Shim)) {
        Write-Host "$Dest already installed for this checkout (unchanged)."
    } else {
        Write-Error ("$Dest already exists; not overwriting it. Remove it yourself or pass another -BinDir.`n" +
                     "You can also run the launcher directly: `"$VenvPy`" -m sim.cli")
        exit 1
    }
}

Write-Host ""
Write-Host "Next steps:"
Write-Host "  `"$Dest`" doctor     # check the setup"
Write-Host "  `"$Dest`"            # start the simulator (http://127.0.0.1:8765/ ; Ctrl-C stops)"
Write-Host "  `"$Dest`" update     # later: pull the latest code and dependencies"
$Dir = Split-Path $Dest
if (-not (($env:Path -split ";") -contains $Dir)) {
    Write-Host ""
    Write-Host "To use 'ffsim' by name, add $Dir to your user PATH (then open a new terminal):"
    Write-Host "  [Environment]::SetEnvironmentVariable('Path', [Environment]::GetEnvironmentVariable('Path', 'User') + ';$Dir', 'User')"
}
