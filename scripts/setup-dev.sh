#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root/backend"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
if command -v npm >/dev/null; then (cd "$root/frontend" && npm install && npm run build); fi
for exe in HandBrakeCLI ffprobe ffmpeg; do command -v $exe >/dev/null || echo "warning: $exe not on PATH"; done
