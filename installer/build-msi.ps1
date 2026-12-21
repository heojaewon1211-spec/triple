# Builds Triple-<version>-x64.msi: a private Python 3.11 (python-build-standalone, through uv, so tkinter
# is included) with Triple and its mcp, voice and windows extras, plus the launchers. Runs on Windows with
# uv and the WiX v5 tool (`dotnet tool install --global wix --version 5.0.2`) on PATH.
#
#   powershell -ExecutionPolicy Bypass -File installer\build-msi.ps1 [-OutDir dist]
param([string]$OutDir = "dist")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$stage = Join-Path $PSScriptRoot "stage"

function Run([string]$exe, [string[]]$argv) {
    & $exe @argv
    if ($LASTEXITCODE -ne 0) { throw "$exe $($argv -join ' ') failed with exit code $LASTEXITCODE" }
}

if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Force $stage, (Join-Path $stage "app"), (Join-Path $stage "bin") | Out-Null

# 1. A relocatable Python 3.11.
$env:UV_PYTHON_INSTALL_DIR = Join-Path $stage "uv-python"
Run uv @("python", "install", "3.11")
$found = Get-ChildItem $env:UV_PYTHON_INSTALL_DIR -Directory -Attributes !ReparsePoint |
    Where-Object { $_.Name -like "cpython-3.11*" -and (Test-Path (Join-Path $_.FullName "python.exe")) } |
    Select-Object -First 1
if (-not $found) { throw "uv did not install Python 3.11 under $env:UV_PYTHON_INSTALL_DIR" }
$pydir = Join-Path $stage "python"
Copy-Item $found.FullName $pydir -Recurse
Remove-Item $env:UV_PYTHON_INSTALL_DIR -Recurse -Force
Get-ChildItem $pydir -Recurse -Filter "EXTERNALLY-MANAGED" | Remove-Item -Force
$py = Join-Path $pydir "python.exe"

# 2. Triple and its extras into it.
Run $py @("-m", "ensurepip", "--upgrade")
Run $py @("-m", "pip", "install", "--no-warn-script-location", "--disable-pip-version-check", "${root}[mcp,voice,windows,edge]")
$version = (& $py -I -c "import importlib.metadata as m; print(m.version('triple'))").Trim()
Run $py @("-I", "-c", "import triple, faster_whisper, sounddevice, mcp, tkinter, uiautomation, edge_tts; print('imports ok')")
& $py -m compileall -q -j 0 (Join-Path $pydir "Lib") | Out-Null  # faster starts; Program Files is read-only
# pip's Scripts\*.exe point at this build folder, not the installed one: the launchers use python -m.
Get-ChildItem (Join-Path $pydir "Scripts") -Filter "*.exe" -ErrorAction SilentlyContinue | Remove-Item -Force

# 3. Launchers, guide, licence and icon.
Copy-Item (Join-Path $PSScriptRoot "app\*.cmd") (Join-Path $stage "app")
Copy-Item (Join-Path $PSScriptRoot "bin\*.cmd") (Join-Path $stage "bin")
Copy-Item (Join-Path $root "LICENSE") (Join-Path $stage "app\LICENSE.txt")
# docs\(getting started, Korean).md: named by Python so this script stays ASCII for Windows PowerShell.
Run $py @("-I", "-c", "import shutil, sys; shutil.copy(sys.argv[1] + '/docs/\uc2dc\uc791\ud558\uae30.md', sys.argv[2])", $root, (Join-Path $stage "app\Getting-Started-ko.txt"))
$icon = Join-Path $root "plugins\triple\.claude-plugin\icon.png"
Run $py @("-I", "-c", "import sys; from PIL import Image; Image.open(sys.argv[1]).save(sys.argv[2], sizes=[(16,16),(32,32),(48,48),(64,64),(256,256)])", $icon, (Join-Path $stage "triple.ico"))

# 4. The MSI.
New-Item -ItemType Directory -Force $OutDir | Out-Null
$msi = Join-Path (Resolve-Path $OutDir) "Triple-$version-x64.msi"
Run wix @("build", (Join-Path $PSScriptRoot "triple.wxs"), "-arch", "x64", "-d", "Version=$version", "-d", "StageDir=$stage", "-o", $msi)
Write-Host "built $msi ($([math]::Round((Get-Item $msi).Length / 1MB)) MB)"
