# One-time development setup on Windows. Safe to re-run.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location (Join-Path $root "backend")
if (-not (Test-Path ".venv")) { py -3 -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Set-Location (Join-Path $root "frontend")
if (Get-Command npm -ErrorAction SilentlyContinue) { npm install; npm run build }
else { Write-Warning "Node.js not found: using the UI build shipped in frontend\dist (if present)." }
foreach ($exe in "HandBrakeCLI", "ffprobe", "ffmpeg") {
  if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { Write-Warning "$exe not on PATH (see docs\DEVELOPMENT.md)" }
}
Write-Host "Done. Start with .\scripts\dev.ps1"
