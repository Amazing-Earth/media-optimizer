# Decisions log

| Date | Decision | Status |
|---|---|---|
| 2026-12-15 | Build an independent optimiser rather than fork Tdarr (closed) or Optimisarr/Compressarr | Decided by the owner |
| 2026-12-15 | Licence: GPL-3.0 (allows reuse of GPL-3.0 code from Optimisarr, Compressarr, Unmanic) | Decided by the owner |
| 2026-12-15 | Working name "Media Optimizer"; final name TBD (Optimizarr and Optimisarr are taken) | Open |
| 2026-12-15 | Python/FastAPI/SQLite backend, React/TS/Tailwind frontend | Adopted for the scaffold |
| 2026-12-15 | New installs default to Manual approval; approval keeps the original in a recovery folder | The second part replaced on 2026-12-17 |
| 2026-12-15 | Dolby Vision sources are flagged for review, never auto-converted | Replaced on 2026-12-16 |
| 2026-12-15 | GPU encoders are only used automatically after a passing test encode on the machine | Adopted |
| 2026-12-15 | New-file watching: watchdog notifications plus a regular rescan; both library switches off by default | Adopted |
| 2026-12-15 | OpenSubtitles on the back burner, off by default | Decided by the owner |
| 2026-12-15 | Windows package: PyInstaller one-folder, a pywin32 service and an Inno Setup installer (details below) | Adopted; tested on this PC |
| 2026-12-15 | Automatic decoding uses the graphics card only where it measured at least 15% faster; imported HandBrake presets become editable profiles instead of running as they are, so every result can be checked | Adopted |
| 2026-12-15 | Converted files are skipped for every profile. The name ending " - converted" is used when both files are kept; a replaced file keeps its name and carries a tag instead, so subtitles, Radarr, Sonarr and Plex still match | Adopted |
| 2026-12-15 | Subtitles are never burned in; text subtitles only | Decided by the owner |
| 2026-12-16 | The installed app runs while its user is signed in by default, so network drives work without a password. The background service stays as a choice | Decided by the owner |
| 2026-12-16 | The quality profiles stay, with *Custom* at the bottom of the list | Decided by the owner |
| 2026-12-16 | Start with Windows uses the `Run` key of the user: no administrator needed, and it shows in Task Manager. A scheduled task would need administrator rights | Adopted |
| 2026-12-16 | A popup with Cancel and Continue asks before subtitle tracks picked by hand are left out, instead of a tick box; each live graph has its own colour | Decided by the owner |
| 2026-12-16 | Live graphs ("Idea B") on the Queue page, and on the Dashboard above Converting now | Decided by the owner |
| 2026-12-16 | With more than 6 subtitle tracks, the Convert screen suggests keeping only the user's languages. A library keeps all tracks unless it is set otherwise | Adopted |
| 2026-12-17 | Approving deletes the original. The recovery folder is a choice in Settings, off by default | Decided by the owner |
| 2026-12-16 | OpenSubtitles: the app's own key is built into the setup, and people enter only their account | Adopted; key not registered yet |

## Windows package (2026-12-15)

| Part | Choice | Others considered |
|---|---|---|
| Own Python | **PyInstaller 6.22, one folder.** Installed from PyPI, collects only what is used (69 MB), gives the program its own name and icon. One folder rather than one file, because a one-file program unpacks itself to a temporary folder at every start. | Embeddable Python: also sound, and gives a real `python.exe` for ffsubsync, but packages must be copied in by hand. With PyInstaller, the program calls itself with `--ffsubsync` instead. |
| Service | **pywin32, inside our own program.** Windows talks to the app directly, so stopping it ends conversions cleanly, and there is no extra program to ship and trust. | WinSW (2.15.0, 2026-12-12, MIT) is maintained and would be the fallback. Shawl (1.9.0, 2026-05) and Servy (11.1, 2026-12) are maintained too. NSSM's releases are the oldest of these. |
| Installer | **Inno Setup 6.7.** One script, normal uninstaller, can ask about data on removal. | WiX/MSI: better for company-wide roll-out, more work, no benefit here. |
| Service account | **`NT SERVICE\MediaOptimizer`**, a virtual account without administrator rights. The web pages have no sign-in yet, so the process behind them should not control the computer. Can be changed in services.msc, which network shares usually need. | LocalSystem: full control of the computer, and still refused by most home servers. |

Release dates were read from PyPI and the GitHub releases pages on 2026-12-15.
| 2026-12-16 | Dolby Vision and HDR10+ are kept by default. With a graphics card dovi_tool and hdr10plus_tool put them back; these two are in the setup, MKVToolNix comes from winget | Approved by the owner |
