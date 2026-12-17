# Competitive analysis

Checked 2026-12-15 by cloning each repository (shallow) and reading its licence, README and code layout.
Licences were read from each repository's LICENSE file, not assumed.

## Media optimisation projects

| Project | Licence | Stack | Activity | What it already does | Gap vs our spec |
|---|---|---|---|---|---|
| **Tdarr** | Proprietary EULA (repo holds only docs/compose files; core is closed) | Node | Very active | Distributed workers, HandBrake + FFmpeg, plugin flows, libraries, health checks | Not open source; flow/plugin model is the complexity we want to avoid |
| **Optimisarr** (Jellman86) | **GPL-3.0** | C#/.NET server in Docker, Windows/macOS tray "sidecar" workers | Very active (commit 2026-12-11) | Verified replacement, quarantine/rollback, per-library auto-optimise, CPU/NVENC/QSV/AMF/VA-API, pause on Plex/Jellyfin streams, remote workers | **FFmpeg only (no HandBrake)**; server is Docker-first, Windows only as a worker; already covers most of our "safety" differentiators |
| **Compressarr** | **GPL-3.0** | C#/.NET 10, Windows tray + web UI, signed installer | Very active (v3.2, 2026-11-20) | HandBrakeCLI (default) or FFmpeg, auto-installs HandBrakeCLI, watch-folder lanes, Sonarr/Radarr unmonitor, scheduler, TMDB renamer, crash journal, notifications | **Windows only**; designed to sit *between* the Arrs and the library (pre-import watch folders), not to optimise an existing library in place; no storage analytics/library browser |
| **Unmanic** | **GPL-3.0** | Python, plugin system | Active (2026-08) | Continuous library optimisation, workers, plugins | Docker/Linux oriented; plugin stack required; FFmpeg-based |
| **Pressarr** | MIT | Node/TypeScript, Docker | Moderate (2026-09) | Folder watch, FFmpeg HEVC/H.264, skip-if-larger, frontend/worker cluster | Docker only, FFmpeg only, minimal verification |
| **Sortarr** | MIT | Python + JS | Maintenance mode (2026-06) | **Read-only** analytics across Sonarr/Radarr/Plex/Jellyfin: sizes, bitrates, codecs, drill-down | Analysis only, no conversion. Good UX reference for our Movies/TV pages |
| **Optimizarr** (patrix87) | **PolyForm Noncommercial** (not open source) | Python | 2026-06 | Finds smaller *releases* via Radarr/Sonarr instead of re-encoding | Different approach; licence forbids reuse in a free/open project without care |
| FileFlows | Freemium, partly closed | .NET | Active | Flow-based processing, hardware detection | Paid tiers; flow designer |

### What this means

* The two strongest open competitors (Optimisarr, Compressarr) are both **GPL-3.0 and actively maintained**. Between them they already have verified replacement, rollback, HandBrake automation, Arr integration and Windows support.
* **No project combines all of**: native Windows server (no Docker), HandBrakeCLI as the engine, *in-place* optimisation of an existing library with an Arr-style Movies/TV browser, and storage-recovery analytics. That combination is our niche.
* If we license our project GPL-3.0, we may legally study and reuse code from Optimisarr, Compressarr and Unmanic (with attribution). MIT would forbid copying their code into ours.

## REGTeches (Ronald Goodchild) repositories

All four checked repositories are **MIT** (Copyright 2026 Ronald Goodchild (REGTeches)).

| Repository | Implementation findings |
|---|---|
| media-stack-installer | One 3,551-line PowerShell script (`Install-REGTechesMediaStack.ps1`) plus update/uninstall scripts, a small C# tray app and a static HTML dashboard. Requires an elevated PowerShell. Downloads Arr releases via the GitHub `releases/latest` API with `Invoke-WebRequest`; **no checksum or signature verification was found**. Wraps portable console builds as Windows services with **NSSM 2.24** (auto-start, restart-on-exit, `sc.exe failure` actions, stdout/stderr logs). Reads Arr API keys from each app's `config.xml` after first start, then wires apps together over their REST APIs. |
| media-stack-ubuntu | Bash + Docker Compose with a few Python helpers. |
| appforge | Python GUI over Winget/Chocolatey. |
| noc-dashboard | Python web dashboard (29 .py, 9 HTML templates). |


## Recommendation

Build our own optimiser, focused on the niche above, licensed **GPL-3.0** so we can legitimately borrow proven pieces from Optimisarr/Compressarr/Unmanic. Revisit contributing upstream (Compressarr in particular) if the owner prefers less maintenance over owning the product.
