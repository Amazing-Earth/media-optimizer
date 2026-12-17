# Run Media Optimizer from source. Data stays in %LOCALAPPDATA%\MediaOptimizer unless MEDIAOPT_DATA_DIR is set.
$root = Split-Path -Parent $PSScriptRoot
Set-Location (Join-Path $root "backend")
& .\.venv\Scripts\python.exe -m mediaopt
