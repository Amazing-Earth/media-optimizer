# Development

Install once, then just pull new code and restart. Your settings, database and scan cache live in the data folder, not in the source tree, so updates never wipe them.

## Prerequisites (Windows)

1. Python 3.11+ from python.org (tick "Add to PATH").
2. Node.js 20+ (only needed to rebuild the UI).
3. HandBrakeCLI: download the **command line** version from https://handbrake.fr/downloads2.php and unzip `HandBrakeCLI.exe` to `C:\Program Files\HandBrake\` (or put it on PATH, or set `MEDIAOPT_HANDBRAKE`).
4. FFmpeg (includes ffprobe): e.g. `winget install Gyan.FFmpeg`, or unzip to `C:\ffmpeg\bin`.
5. Optional, to keep Dolby Vision and HDR10+ with a graphics card: `winget install MoritzBunkus.MKVToolNix`, and `build\tools` (filled by `build-installer.ps1`) on PATH for dovi_tool and hdr10plus_tool. Without these the tests for it are skipped.

## First run

```powershell
cd "<repo>"
.\scripts\setup-dev.ps1     # creates backend\.venv, installs packages, builds the UI
.\scripts\dev.ps1           # starts the app on http://127.0.0.1:7979
```

Linux: `./scripts/setup-dev.sh` then `./scripts/dev.sh`.

## Day to day

* **Backend change:** stop with Ctrl+C and run `dev.ps1` again. The queue is restored on start, and any encode that was interrupted restarts from the beginning. Avoid restarting while a job is in the *replacing* state (the journal will still recover it).
* **UI work with hot reload:** keep `dev.ps1` running and, in a second window, `cd frontend; npm run dev`, then open http://localhost:5173.
* **Tests:** `cd backend; .venv\Scripts\pytest` (unit tests always; end-to-end tests run when HandBrakeCLI, ffmpeg and ffprobe are installed). Add `--basetemp <an empty folder>`; without it, a test run started by another account fails on the shared temporary folder. A full run takes about ten minutes. Do not edit the code while it runs.

## Test media only

Never point a development build at your real library. Generate a synthetic library and use a separate data folder:

```powershell
python scripts\make_test_media.py D:\MediaOptimizerTest
$env:MEDIAOPT_DATA_DIR = "D:\MediaOptimizerTest\.data"
.\scripts\dev.ps1
```

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `MEDIAOPT_DATA_DIR` | `%LOCALAPPDATA%\MediaOptimizer` from source, `%PROGRAMDATA%\MediaOptimizer` installed | Database, journal, work files, logs |
| `MEDIAOPT_PORT` | `7979` | Web port |
| `MEDIAOPT_HOST` | `127.0.0.1` | Bind address (non-local refused without `MEDIAOPT_ALLOW_REMOTE=1`) |
| `MEDIAOPT_HANDBRAKE` / `MEDIAOPT_FFPROBE` / `MEDIAOPT_FFMPEG` | auto-detect | Engine paths |
| `MEDIAOPT_NO_WORKERS` | unset | `1` disables conversion workers |
