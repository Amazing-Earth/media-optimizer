# Media Optimizer change log

**Upgrading from 0.1.7.1 or later?** Install the [latest release](https://github.com/Amazing-Earth/media-optimizer/releases/latest) (now 0.1.7.24) directly. It includes all the changes listed below. The entries describe each version at the time it was built; versions without a download of their own are included in the next release.

| Version | Main changes |
| --- | --- |
| 0.1.7.27 | Sound track checks: nothing for the end of the file, a quiet note for glitches the original has too, a warning before leaving out a language |
| 0.1.7.26 | Doubled-up time stamps no longer fail the decode check |
| 0.1.7.25 | Approved files saved one at a time with a progress bar; pages no longer jam on a slow server |
| 0.1.7.24 | Dolby Vision 8.6 that comes back labelled 8.1 passes the check; Try again with the processor only for picture failures; seven review fixes (convert again, sound tracks, Don't convert, Convert window size, paused time, scan on adding) |
| 0.1.7.23 | Files with paths over 260 characters are scanned and converted; scan problems show on the library; Other videos page |
| 0.1.7.22 | Don't convert button (hides a video without removing it), green Convert button, sortable TV Shows page with convert time per series |
| 0.1.7.21 | Longer size samples (a minute per video) and Try again with the processor after a failed check on the graphics card |
| 0.1.7.20 | Sound track problems go to Review instead of failing, faster Subtitles page, pause buttons on the running video |
| 0.1.7.19 | Pause now: freeze running conversions and carry on from the same point |
| 0.1.7.18 | Expanded setup wizard, clearer Settings (Plex & Subtitles grouped), auto-http:// URLs, accurate sample speed |
| 0.1.7.17 | Background 2×10s sample testing on library load & new arrivals with convert-time estimates |
| 0.1.7.16 | Fixed size estimator for already-compressed files and added pre-encode 3-clip sample check |
| 0.1.7.15 | Official PSF-signed embeddable Python runtime (removes PyInstaller) and Explorer focus fix |
| 0.1.7.14 | NVDEC GPU decoding for Dolby Vision Profile 7 remuxes |
| 0.1.7.13 | Post-update GPU & CPU encoder test prompt and processor encoder benchmarking |
| 0.1.7.12 | Auto-benchmarked 4K NVIDIA split-frame encoding and CUDA file verification |
| 0.1.7.11 | Faster Approve and Reject on Windows for protected copies |
| 0.1.7.10 | Fixed missing synced subtitle lines and checked playback order |
| 0.1.7.9 | Clearer Review, Queue and startup recovery progress |
| 0.1.7.8 | Daily update checks and a link to the new version on GitHub |
| 0.1.7.7 | Upgrade and About controls |
| 0.1.7.6 | Filter Movies by savings and decide which verified conversions to keep |
| 0.1.7.5 | Cancellation, track selection, title detection, recovery and Windows setup fixes |
| 0.1.7.4 | Safer approval, subtitle handling, HDR verification, scanning and local access |
| 0.1.7.3 | Checksum verification, recovery after interruption and accurate disk savings |
| 0.1.7.2 | Match mapped drives to network shares in connected apps |
| 0.1.7.1 | Subtitle choices, progress indicators and Batch Convert details |

### Before installing 0.1.7.18

1. Finish active jobs and check **History** for unfinished replacements. Keep the original, backup, staged file and recovery journal until the outcome is clear.
2. Finish reviewing any conversions made before 0.1.7.3 if possible. After upgrading, those jobs lack a saved verification checksum. **Dismiss** keeps both files. Run the conversion again to create a result you can approve.
3. Check **Settings → Originals**. Approval deletes the original by default. Turn on recovery if you want to retain it. Review automatic libraries because smaller savings can now qualify for conversion.
4. Rescan your libraries to refresh eligibility. Clear the **Movies** percentage filter to see items with small or unknown savings.

## 0.1.7.27 · Local Windows build · 27 December 2026

* **No sound track alarm for the end of the file.** The last sound packet is often cut short where a file ends, a few hundredths of a second after the credits. That is no longer reported as a problem.
* **A glitch the original has too is a quiet note.** When a sound track has a short glitch at the same moment in the original, the conversion copied it faithfully and converting again would not mend it. It now appears among the warnings ("has a short glitch at about 3:00, the same as the original") instead of the yellow box that offers to convert again without the track. Results checked before this version are sorted the same way.
* **Warning before leaving out a language.** If the track with a problem is the only one in its language, for example the only English track among Russian ones, the Review page says so, and Convert again without this track asks first.

## 0.1.7.26 · Local Windows build · 26 December 2026

* **Videos with doubled-up time stamps pass the decode check.** Some variable frame rate videos, such as AI-upscaled 60 fps remuxes, have frames that share a time stamp. FFmpeg's null output complains about that ("non monotonically increasing dts"), and the check counted it as a decoding error, even though the original gives the same message and the picture decodes fine. That message is now ignored; real decoder errors still fail the check.

## 0.1.7.25 · Local Windows build · 25 December 2026

* **Approved files are saved one at a time**, in the order you approve them. Approving many at once used to copy them all to the server together, which jammed the network, slowed conversions to a crawl and froze the pages. The Review page shows the one being saved with a progress bar, and the others as "Waiting to save". A file waiting its turn is still waiting for approval: Reject still works, and after a restart you approve it again.
* **Pages no longer jam when the server is slow.** A page waits for an answer before asking again, and the app remembers free space for a minute. Before, a slow free-space check (6 seconds or more on a busy network share) piled up requests until every Media Optimizer tab sat on "Loading".

## 0.1.7.24 · Local Windows build · 25 December 2026

* **Dolby Vision 8.6 passes the check.** UHD Blu-ray discs label their HDR10 picture underneath Dolby Vision as 8.6. When Dolby Vision is put back, MKVToolNix labels the same thing 8.1, and the check failed the conversion even though Dolby Vision was in every frame. Both are now accepted, with a note in the results. A real change, such as to 8.2 (SDR) or 8.4 (HLG), still fails.
* **Convert again without a track** checks first that the video can be queued again, and only then deletes the finished copy. Before, a refusal (for example a video marked Don't convert) could leave you with neither.
* **Leaving out the last sound track in your languages** no longer brings back every track, including the one left out. The other languages are kept instead.
* **The processor box on Review** looks at the newest failed conversions. Before, with many failures, it could look only at old ones.
* **Don't convert** also takes the video out of the queue if it is waiting there, and test encodes skip it.
* **The Convert window** shows the size from the test encode when there is one, like the lists do.
* **Pause now** no longer counts towards the time of a step.
* **A new library is scanned as soon as it is added**, also with Watch for new media off.
* **Try again with the processor** is offered only when the picture itself failed its check (it did not play cleanly, or its length or size changed). For Dolby Vision, HDR, sound or subtitle checks the processor would give the same result.

## 0.1.7.23 · Local Windows build · 24 December 2026

* **Long file paths.** Downloaded folders often have very long names, and a folder plus file name over 260 characters could not be read on Windows without the "long paths" system setting: the scan found the files but analysed none. The app now opens such files itself for scanning, checking and replacing, and HandBrake reads them through a temporary drive letter for the folder. Nothing on the system is changed.
* **Other videos page.** Libraries of the type Other get their own page under Media, like Movies. It shows in the menu only when such a library exists.
* **Scan problems show on the library.** If a scan finds files it cannot read, the library card says how many and shows the first reason, instead of only the Events page.

## 0.1.7.22 · Local Windows build · 24 December 2026

* **Don't convert.** A yellow button beside Sync subtitles on the Movies and TV Shows pages, in the selection bar and in a video's details. The file stays exactly where it is and stays in the library, but it is hidden from the lists, left out of the savings totals, Batch Convert and size sampling, and never queued, even in a library that converts new files by itself. The **Don't convert** filter lists them, with **Show again** to bring one back.
* **Sorting on the TV Shows page.** Click any column (Series, Seasons, Episodes, Total size, Est. savings, or the new Savings %) to sort the series. A series' episodes stay inside it, and the choice is remembered.
* **Convert time per series.** The TV Shows page shows how long converting a series' worthwhile episodes would take, one after another, from their size tests (sortable too). Hover for how many episodes have their own test.
* **Green Convert button**, a little bigger, on the Movies and TV Shows pages, in Batch Convert and on Start converting.

## 0.1.7.21 · Local Windows build · 24 December 2026

* **Better size estimates.** The two sample clips per video are now 30 seconds each instead of 10, a minute of the film in all, before converting and in the background. Videos sampled earlier keep their old estimate until you press **Resample** on the Libraries page.
* **Try again with the processor.** When a conversion that used the graphics card fails its check, the Review page lists it with **Try again with the processor** (the processor encodes and reads the picture this time) or **Hide**. Sound tracks left out earlier stay left out.

## 0.1.7.20 · Local Windows build · 24 December 2026

* **Sound track problems no longer fail the whole conversion.** If the check finds a sound track that does not play cleanly while the picture does, the app checks each track on its own and looks at the same moment in the original. The result goes to **Review** with a list such as *"Sound track 1 (Italian, AC3 5.1) does not play cleanly from about 4:12. The original has the same problem"*. Approve it as it is, or choose **Convert again without this track**. Problems in the picture still fail, as before. Automatic libraries wait for approval in this case.
* **Faster Subtitles page.** The database gets an index for finding a video's subtitles. Since 0.1.7.15 the newer SQLite in the signed Python no longer built it on the fly, so each refresh read every subtitle entry for every video (0.8 s on a large library, now 0.03 s). Database version 16.
* **Pause buttons on the running video.** **Pause after this video** and **Pause now** sit under the Cancel button of the video being converted on the Queue page, and on the Dashboard's *Converting now* card. The page header keeps Pause or Resume only while nothing runs.

## 0.1.7.19 · Local Windows build · 22 December 2026

* **Pause now.** The Queue page offers **Pause after these videos** (as before: running conversions finish, the next ones wait) and **Pause now**. Pause now freezes HandBrake, FFmpeg and the other helper programs where they are. **Resume processing** carries on from the same point without starting over. Running videos show **Paused** in the queue.
* What Pause now cannot freeze: saving the new file in place of the original finishes first, so a replacement is never left half done. If the app closes while paused, the current step starts again next time, as before.
* Time limits on helper programs no longer count the time they were paused, so a long pause does not make a step fail.
* The tray icon's **Pause conversions** still pauses after the running videos. Its **Resume** also continues a Pause now.

## 0.1.7.18 · Windows release · 21 December 2026

* **Expanded first-run setup wizard (`Welcome.tsx`):** Added **Quality profile**, **Hardware**, **Watch folders for new movies & shows** *(on by default)*, **Subtitle tracks**, and **Add synced subtitle tracks during conversion** directly in setup so new libraries start with your real preferences right away.
* **Fixed fresh-install encoder-test popup race (`api/app.py`):** Added `hw_test_running` and suppressed `hw_test_needed` while a hardware test is already running so `"Updated — Test your encoders"` never pops up over the Welcome wizard's initial benchmark.
* **Installer pause clarity (`packaging/installer.iss`):** Updated the engine-setup status message to note that installing HandBrakeCLI, FFmpeg, and MKVToolNix can take up to a minute depending on your system.
* **Accurate background sample speeds & waiting for GPU test (`sampler.py`, `MediaTable.tsx`):** Background sampling now waits for any active hardware benchmark to finish first, reads HandBrake's live stdout encoding `fps` (excluding startup and network-seek overhead) so `~Xm` convert-time estimates stay accurate, and renders `Sampled · ~Xm` cleanly on its own line underneath the savings size.
* **Reorganized Settings into Processing, Integrations, and Subtitles (`Settings.tsx`, `SubtitleSources.tsx`, `MediaServerCard.tsx`, `ArrCard.tsx`):** Added clear section dividers and moved **Jellyfin** up under **Integrations** and **Plex** down into **Subtitles** (with a clickable Plex Support link, exact **Get Info → View XML → `X-Plex-Token=`** instructions, and VPN `10.x.x.x` note) so clicking **Settings** from the Subtitles page lands right on everything you need.
* **Easier server address & token inputs (`ArrCard.tsx`, `SubtitleSources.tsx`, `integrations.py`):** Typing just an IP or hostname automatically adds `http://` and the app's default port (`:32400`, `:8096`, `:7878`, `:8989`). Masked API key and Plex token inputs now use a non-password-manager masked field with a show/hide eye button (stopping Google Password Manager popups), keep your typed token on failed saves, and show a clearer message when changing an address requires re-entering the key.

## 0.1.7.17 · Local Windows build · 21 December 2026

* **Background 2×10s sample testing on library load & new arrivals (`sampler.py`, `db.py` migration #15):** Automatically encodes two 10-second clips at 25% and 70% into each video in the background (at below-normal priority, yielding whenever a conversion runs or someone is streaming), caching both the predicted output size and measured encoding speed (`sample_fps` → estimated conversion time) per file and profile.
* **Hardware-aware across all systems:** Under **Automatic** *(default)*, libraries using a verified GPU encoder (NVIDIA NVENC, Intel QSV, AMD VCE) bulk-sample in the background and start conversions immediately with no redundant test sample. Processor-only libraries sample individual new arrivals in the background and otherwise test right before converting so scans stay light.
* **Live sampling UI & smarter new-file watching:** **Movies** and **TV Shows** show **Sampled · ~Xm** estimates, live progress banners with Pause/Resume, and **Already compressed** badges right in the library list. **Libraries** cards show per-library sampling progress, and **Watch this folder for new files** now defaults to checked for new libraries.
* **4-mode Size & speed sample check setting (`ProcessingCards.tsx`):** Choose **Automatic**, **Always on library load & new files**, **Before converting only**, or **Off** under **Settings → Processing**.

## 0.1.7.16 · Local Windows build · 21 December 2026

* **Fixed static size estimator (`rules.py`):** Removed the forced 10% reduction cap on already-efficient HEVC/AV1/VP9 sources so already-compressed files no longer promise fake savings before conversion. HEVC-to-HEVC re-encodes now include a 20% re-encode margin over the profile target bitrate, and HEVC-to-H.264 uses `max(profile_bps, src_video_bps * 1.25)`. Existing libraries refresh their estimates automatically on first startup.
* **Pre-encode 3-clip sample size check:** Before spending time on subtitle sync and a full conversion (for videos 3 minutes or longer when enabled), Media Optimizer encodes three 10-second sample clips at 20%, 50%, and 80% through the video to predict the real output size. If the predicted output would save less than 5% (or grow), the job ends cleanly as **Already compressed** (`skipped`, not **Failed**), keeps the original untouched, updates the library estimate, and offers **Convert anyway** in History to bypass the sample check if you still want to convert.
* **Settings toggle:** Added **Size check before converting** under **Settings → Processing** (`sample_check`: Automatic / Off, default Automatic).

## 0.1.7.15 · Windows release · 21 December 2026

* **PSF-signed embeddable Python runtime:** Replaced PyInstaller's unsigned bootloader (`MediaOptimizer.exe` / `MediaOptimizerTray.exe`) with Python 3.12.10's official embeddable runtime signed by the Python Software Foundation (`python.exe` / `pythonw.exe`). Eliminates the Windows Defender `Trojan:Win32/Bearfoos.A!ml` false positive on installed app binaries; upgrading over `0.1.7.14` or earlier closes and removes the legacy PyInstaller executables automatically.
* **Open folder & Play focus fix:** Restores and brings File Explorer (or the launched video player) to the front of Chrome instead of flashing in the background taskbar.
* **Installer upgrade robustness:** Always checks for running app instances inside the target directory even if the Windows Uninstall key was removed (e.g. by antivirus quarantine).

## 0.1.7.14 · Local Windows build · 20 December 2026

* **NVDEC GPU decoding for Dolby Vision Profile 7 remuxes:** Enables NVDEC hardware decoding on dual-layer Dolby Vision Profile 7 sources (4K UHD Blu-ray remuxes) when encoding with NVENC, removing the CPU decoding ceiling when paired with 4K split-frame encoding.
* **Safe scope and automatic fallback:** Keeps CPU decoding for CPU encoders (`dyn.how == "encoder"`), non-NVDEC hardware decoders (such as Intel QSV), and other Dolby Vision profiles. If NVDEC ever fails on an unusual disc, the existing fallback chain retries without split-frame and then on CPU decoding automatically.

## 0.1.7.13 · Local Windows build · 20 December 2026

* **Post-update encoder test prompt:** Right after an update, Media Optimizer opens a prompt asking you to run **Test GPU & CPU encoders** (or skip for the current version) so your graphics card and processor speeds stay verified and tuned after every upgrade.
* **CPU encoder benchmarking:** The hardware test now also benchmarks `x265_10bit`, `svt_av1_10bit`, and `x264` on a short generated clip and displays their fps under **Settings → Graphics card & processor** along with the last tested version.
* **Split-frame threshold tweak:** Lowered the auto-enable threshold for benchmarked 4K split-frame encoding from `1.15×` to `1.10×` (still requiring `size_ratio <= 1.10` and `gpu_workers <= 1`) so real dual-NVENC gains like `64 → 75 fps` are consistently enabled.

## 0.1.7.12 · Local Windows build · 20 December 2026

* **4K split-frame encoding:** Automatically benchmarks default vs split-frame encoding (`-x split_encode_mode=forced`) on `nvenc_h265_10bit` and `nvenc_av1_10bit` during **Settings → Graphics card → Test graphics encoders**. Enables automatically on 4K videos (no downscale below 4K) when **1 GPU worker** is set, speedup is at least 15%, and size ratio is within 1.10×. Falls back automatically without split-frame (and then CPU decoding if needed) on any error.
* **CUDA-accelerated file verification:** Automatically benchmarks CPU vs CUDA decoding (`-hwaccel cuda -hwaccel_output_format cuda`) and proves CUDA catches a truncated corrupt file before enabling. Any non-timeout, non-cancelled CUDA error falls back to CPU decode verification so unsupported codecs pass and corrupt files are confirmed and rejected.
* **Settings toggles:** Added **Automatic / Off** switches for split-frame encoding (**Graphics card**) and CUDA file verification (**Check of converted files**), plus measured speed readouts. Run **Test graphics encoders** once after upgrading to benchmark and enable both on compatible NVIDIA GPUs.

## 0.1.7.11 · Windows release · 20 December 2026

* Approve and Reject can reuse the check performed when saving a new conversion next to the original. While the converted copy waits in Review, it can be played but Windows blocks edits through ordinary file writes.
* The app checks the identity of the open file before acting. If the protection is unavailable, for example after restarting the app or on an incompatible share, the full content check still runs. Recovery after an interrupted replacement continues to check the entire file.
* Conversion checks and verification of the saved copy remain in place. The app never treats a matching name, file size or timestamp alone as proof.

## 0.1.7.10 · Local Windows build · 20 December 2026

* Fixed synced subtitles that disappeared after the first line when an existing track had long gaps. The app uses MKVToolNix when adding text beside picture subtitles if available.
* The app now counts the added lines and checks that the player receives them in time. This adds a read of the temporary file. When FFmpeg delivers lines late, the app retries with MKVToolNix if available, without re-encoding the video.
* If the new track cannot be verified, the app discards the faulty temporary copy. It keeps the conversion for manual review when all required original tracks are available. If a required track would be lost, it stops the job and keeps the original.
* This change applies to future conversions. Previously converted movies are unchanged.

## 0.1.7.9 · Local Windows build · 20 December 2026

- **Review** shows which job is being checked or saved. Other reviews stay usable. A confirmed batch locks only its own items. Jobs with warnings still require individual decisions. A failed request identifies the job and restores the controls.
- **Conversion Queue** distinguishes loading, connection errors and an empty list. Retry a failed load without changing tabs. Approving a conversion next to its original now reports progress while checking both the staged file and the replacement.
- **Startup** opens a small Windows status window while the dashboard starts. After an interruption it shows the movie or episode being verified, progress and the amount read. Large files can take several minutes. Keep the app running and drives connected.
- **Hide** and the window’s close button leave recovery running. Click the tray icon or launch the app again to bring the same window forward. The browser opens when the dashboard is ready. Quiet startup stays quiet until you ask to open the app. Quitting during recovery asks for confirmation.
- **Windows setup** applies permissions using Windows security identifiers, including when the service name is unavailable. The GitHub installer workflow uses updated actions.

## 0.1.7.8 · Windows release · 19 December 2026

* The running app checks GitHub every 24 hours and catches up on startup. One saved result covers all browser tabs and restarts. The check sends no library or job data.
* A banner shows the new version and links directly to its GitHub release page. A green dot also appears on Upgrade. The dialog shows the last successful check and includes Check now and a daily check preference. Failed checks can be retried manually. Downloads and installation remain manual.
* The banner is visible across the app on desktop and mobile. **Download on GitHub** opens the exact release page in a new tab. If a matching Windows installer is missing, the link reads **View release on GitHub**.
* The app can check while the browser is closed. It remembers the last attempt across restarts, shares concurrent checks and waits 24 hours after each attempt, including manual checks and failures. **Check now** still works with daily checks off.
* The checker uses the public release feed. It ignores drafts, prereleases and local builds. Network errors, timeouts, rate limits and invalid responses have separate messages. A failed check cannot present a cached result as a new download.

## 0.1.7.7 · Local Windows build · 19 December 2026

* **Upgrade** above the account and version checks the latest public GitHub release when clicked. Newer releases offer notes and, when available, a matching Windows installer. There are no background checks, local installer searches or automatic installs.
* **About** links to Amazing-Earth and the Media Optimizer repository. On narrow screens both controls appear in System Status under Application.
* Install this local build manually to get the new buttons. Older versions have no update check.
* The version comparison handles three or four numeric components and an optional leading “v”. For example, 0.1.7.10 follows 0.1.7.9. Equal and older releases do not prompt an upgrade. Installer checks require an uploaded file with the matching version, name and nonzero size.
* Upgrade and About sit side by side above the account, version and theme. The dialog shows the running version and can be closed with Escape.

## 0.1.7.6 · Local Windows build · 19 December 2026

* Movies opens with a 20% savings filter and sorts by percentage. Change the number or clear it to include unknowns. Your browser remembers the choice. A previous review or rejection for the same file and library profile can supply the last measured size. Other percentages are estimates.
* Removed the savings cutoff from the library and profile editors. The separate minimum file size still applies. Rescan to refresh old eligibility labels. The Movies filter does not change Batch Convert, TV or folder monitoring.
* Any positive estimated saving can now qualify for a batch or an enabled folder watcher. Review automatic settings before upgrading. In manual mode, verified movies and TV episodes wait for approval regardless of savings. Equal or larger results require individual review before replacement. Automatic libraries hold results below their existing replacement permission for review. Separate output and dry run still keep both files.
* History explains earlier minimum-savings rejections. Older discarded outputs cannot be restored by the upgrade. Retry makes a new conversion. A failed integrity check still blocks replacement.
* Counts and pagination now use the same savings filter as the movie list. Changing the filter resets the selection. **Last run** uses a measured result only when the file ID, size, modification time and library profile match. Different conversion settings can still change the result.
* A 20% filter can show a movie estimated to save 25% even if it later saves only 1%. That verified result still goes to Review in manual mode. History and file details explain why an older version kept the original when it missed the old threshold.

## 0.1.7.5 · Local Windows build · 19 December 2026

### Before upgrading

Preserve files and journals that are waiting for recovery. For an interrupted change of file type, inspect the original and new paths before using **Mark recovery resolved**. The app can now recognize the replacement at its new extension when the original path is empty. Move any remaining staged file or backup to safety first. Approval still deletes the original by default unless you enable recovery.

### Changes

- **Queue and files.** Cancellation records the request before waiting for the external program to stop. A newly launched encoder checks for pending cancellation. Separate outputs are checked against the library again before publication. Recovery handles stale Windows case variants and preserves completed conversion history without duplicating it during import.
- **Movies and TV.** File dimensions and release-group suffixes no longer count as years. Missing episode numbers have a readable fallback. Choosing tracks for one eligible video in a larger selection sends that video's ID to preview. You can deselect a picture subtitle that blocks MP4 conversion.
- **Subtitles.** Stopping a Windows extraction prevents fallback attempts. A damaged embedded track can no longer discard a successful audio extraction. The app handles malformed text, inaccessible cached candidates and interrupted saves. A retry keeps the originally selected provider, including Plex. Outstanding subtitle journals block library removal.
- **Profiles.** An H.264 override selects matching H.264 encoders. HDR checks compare known primaries. Multichannel protection now considers only selected tracks and includes DTS, FLAC and MLP.
- **Windows setup.** Upgrade preserves the original user's startup preference. Uninstall requests a graceful tray shutdown and waits for service shutdown. Service mode checks journals before installation, keeps saved mappings when none are available and grants access to existing protected children. Setup checks machine-wide package registration and resolves relative tool links from the link directory.
- **Development.** The loopback development proxy supports same-origin browser requests without relaxing the production API checks. Non-Windows engine discovery works with the service environment flag.

### Other fixes in 0.1.7.5

- An encoder that starts during shutdown or cancellation now sees the stop request. The queue releases its locks before waiting for an external process.
- An interrupted replacement with a different extension must have a nonempty destination with the expected base name inside the library. Unresolved staged files and backups still block acknowledgement. A separate output checks every conflicting record before moving stale entries aside.
- When importing two installations, identical completed replacements merge once. Unfinished conflicts stay separate for inspection. Scanning clears stale probe errors even if the capitalization of a Windows path changed.
- An unreadable subtitle cache entry triggers another candidate or download. A damaged or offline subtitle file no longer prevents recovery of other files. Saving to a separate destination preserves the original external subtitle's recorded size and timestamp.
- Unreadable subtitle journals and older journals without a job ID prevent unsafe library removal. Text decoding handles truncated UTF-16 and undefined characters in older encodings.
- H.264 overrides use 8-bit encoding for compatible SDR sources. HDR sources still reject H.264. Unknown source primaries no longer cause a false verification failure. MP4 audio checks use only selected passthrough tracks. MKV retains its lossless fallback.
- Sign-in upgrades refresh the original user's startup command without re-enabling an entry disabled in Task Manager. A failed service switch clears the busy indicator. Test installations use their own uninstall record. Uninstall can wait for the service even if the main executable is missing.

The [follow-up checklist](docs/REVIEW_0.1.7.5.md) lists the checks and limits. The [test record](docs/TEST_PLAN.md#windows-0175) includes the final Windows results.

## 0.1.7.4 · Local Windows build · 19 December 2026

### Before upgrading

Finish or pause conversions and inspect any pending recovery in History. Preserve the original, backup, staged copy and journal until you know which files are intact. **Mark recovery resolved** acknowledges a manual repair. It does not restore files or free space. If two installations have unfinished work for the same video, check both outputs and backups.

The service needs machine-wide installations of HandBrakeCLI and FFmpeg. Check Status after upgrading. The API accepts only local connections in every launch mode. The old remote override has been retired.

### Changes

- **Approval and recovery.** Bulk approval applies only to the jobs shown at confirmation. Cancellation and replacement take turns. The app rechecks library boundaries, verifies recovery copies before publishing them and returns interrupted, verified conversions to Review where possible.
- **Subtitles.** A forced translation no longer counts as a full dialogue replacement. Saving a new subtitle protects files created by another program. Searches handle expired credentials, legacy text encodings, malformed downloads and duplicate names. Interrupted saves stay available for inspection.
- **Conversion.** Preview reflects manual track choices, Dolby Vision compatibility and required tools. Verification checks HDR depth and colour information, selects the movie stream when cover art comes first and refuses ambiguous timing. Audio layout, crop, preset import and probe handling were corrected.
- **Libraries and queue.** Windows shared readers can stay open while files settle. Scans handle path aliases, repeated events and cancellation. Library removal waits for outstanding work to be resolved. Queue controls, TV selection, settings validation, title parsing and integration refreshes were corrected.
- **Windows.** Setup preserves the startup preference, handles a previous installation folder and surfaces service failures. Service processes use protected tool locations. Setup removes the old broad data-folder read grant.
- **Compatibility.** Includes the 0.1.7.3 safeguards and contributor import fix below. Approval still deletes the original by default. Turn on recovery in Settings to retain it.

### Other fixes in 0.1.7.4

**Files and recovery**

- Review saves the confirmed job IDs and the chosen original-file policy together. Queue controls prevent conflicting actions. Reordering checks the target job and updates its priority.
- The app checks the library boundary during conversion, when publishing a file and when replaying older journals. A cancellation cannot report success once the swap has started. A changed copy survives cancellation.
- Recovery across drives verifies a staged copy before making it visible. Missing destinations retain their history. The app records approval destinations before writing the final files.
- Library removal checks for active scans, jobs, review items, subtitle work and unfinished replacements in the same transaction. Mode switches wait for unresolved journals.

**Picture, sound and tracks**

- AMD AV1 uses the 10-bit encoder for 10-bit work. Preview checks hardware, tools and Dolby Vision compatibility. An unavailable requested encoder is reported before conversion.
- HDR extraction, timestamps and decoding use the movie stream even when the first video stream is cover art. Dolby Vision with an HLG base is recognized separately. Verification checks bit depth, colour primaries and transfer characteristics when known.
- Missing or ambiguous timestamps stop a dynamic HDR merge. Negative times retain submillisecond precision. The app finds the two MKV tools independently, separates diagnostics from parsed output and checks the merge exit status.
- Verification accounts for audio mixdowns and distinguishes DTS-HD High Resolution from lossless audio. Checks cover crop limits, track counts, missing probe values, unusual pixel formats and implausible frame rates.
- Manual track selection carries through to preview. Removing tracks requires separate confirmation. An embedding failure leaves the dialog open. Series selections can use profile overrides. Built-in profile settings, preset imports, profile labels and MP4 comments were corrected.

**Subtitles and connected apps**

- Embedded and external text subtitles retain forced flags. Forced-only subtitles cannot replace full dialogue in the same language. Language aliases and counts of pending subtitle checks were corrected.
- Subtitle saves use unique temporary names and refuse to overwrite files created elsewhere. Subtitle approval, rejection and video replacement cannot race each other. Interrupted saves retain recovery information.
- Searches refresh expired tokens and handle credential errors. Downloads have size limits and reject HTML before caching. Bulk searches keep the chosen release details. Individual retries use the original request.
- Plex library refresh uses the expected request method. Provider and tray requests ignore inherited proxy settings. Scans preserve arrivals during another scan, isolate failed arrivals and skip empty files.
- Library edits refresh eligibility. Settings reject invalid intervals, empty paths, conflicting library roots and work or recovery folders that overlap other libraries. Mapping validation runs before saving. Parallel hardware checks use separate temporary files.

**Windows and local access**

- Console, tray and service launches all bind to the local computer. Browser requests must match the local address and port. Cross-site writes and framing are blocked. Local scripts can still call the API.
- Elevated processes and services use bundled or machine-wide media tools. Windows utilities use full paths. Engine installation retains required support files. Data-folder permissions remove the old broad read grant while preserving explicit custom service permissions.
- Setup checks the previous installation folder and service results. Uninstall handles a missing executable. Cancelled tools are allowed to exit and temporary file locks are retried.
- Windows builds recognize release tags with or without a leading “v”. Publication checks validate filenames, content and links and protect unrelated local changes.

See the [review checklist](docs/REVIEW_0.1.7.4.md) and [Windows results](docs/TEST_PLAN.md#windows-0174) for coverage and limits.

## 0.1.7.3 · Local Windows build · 19 December 2026

### Before approving a conversion

The app now records a SHA-256 checksum when it verifies a conversion. Older jobs waiting for approval have no saved checksum. **Dismiss** keeps both files. Convert the original again to get a result you can approve. This applies to individual and bulk approval.

Approval still deletes the original by default. Turn on the recovery folder in Settings to keep approved originals. If a replacement needs attention, preserve its journal, backup and staged file. Check History and Events before retrying.

### Fixes

- **Replacement.** Manual and automatic replacements compare both the staged file and the file at its final location with the verified checksum. This catches changes that leave the file size unchanged. Rejecting a changed output preserves it.
- **Recovery.** Each replacement uses unique filenames. A stranded original blocks a new attempt. A failed swap can restore an MKV over the same path. If a drive disappears or the outcome is unclear, the journal stays available for recovery.
- **Upgrades.** Merging two older installations keeps each pending conversion with its own job, even if both files were named `job-1.mkv`. A restart can finish publishing the remapped journals.
- **Job status.** Startup checks interrupted jobs against their files. The app records the result before clearing the journal and reports when it still needs to move or delete a backup.
- **Dashboard.** Compression savings and space freed by replacements are separate. Retained originals, pending deletions, hard links and older jobs with unknown outcomes add nothing to confirmed savings. Manual cleanup outside the app is not tracked.
- **Network folders.** Drive matching uses the longest matching full folder path, including drives mapped below a share root.
- **Imports.** Thanks to **o51r15** for [pull request #1](https://github.com/Amazing-Earth/media-optimizer/pull/1). Moving language normalization into its own module fixes an import cycle between track handling and verification. A new test imports each module in a fresh interpreter.
- **Build.** Cleared the frontend lint warnings, rebuilt the browser interface and preserved all four version numbers in the Windows executable. The README banner and author links were also updated.
- **Review and recovery.** Individual and bulk approval require a verified output checksum. A locked original can be retried later. The journal stays available if the app cannot determine the result, including when a network share disappears. Check History and Events before retrying.

### Validation

The [Windows test report](docs/TEST_PLAN.md#windows-0173) covers 492 passing tests, one Windows privilege skip, a follow-up run of 98 tests, 13 browser pages and two conversions with the packaged app. The installer was built locally. Installation, service upgrades and live network shares remain untested for this build.

## 0.1.7.2 · Local Windows build · 18 December 2026

- Mapped Windows drives and their equivalent network share paths now match when Media Optimizer and a connected app use different names for the same folder.
- Plex, Radarr, Sonarr and Jellyfin use the same matching rule. This fixes cases where a TV episode was visible locally but Plex subtitle lookup reported that the video was outside its configured folders.
- In sign-in mode the app uses the current user's drive mappings. The Windows service can use saved mappings even when those drive letters are unavailable to it. A regression test covers the mapped path and share.
- The packaged app reported 0.1.7.2. The Windows suite recorded 420 passes and one skip.

## 0.1.7.1 · Windows prerelease · 17 December 2026

[Original release and download](https://github.com/Amazing-Earth/media-optimizer/releases/tag/0.1.7.1)

### Convert and Batch Convert

- Convert separates subtitle choices into two numbered steps. First choose the tracks to keep, then find or add text subtitles. Larger headings, stronger dividers and clearer buttons make the options easier to find.
- For several movies, search the selected titles that have missing or picture-only subtitles. The window shows progress and offers Stop. Starting a conversion while a search is running asks for confirmation. Track choices remain available when the existing tracks are in other languages.
- Expanded Batch Convert rows show video dimensions, HDR, format, audio codecs and track counts, file size and estimated savings. Narrow windows retain the title and size. **Check all** and **Uncheck all** change the selection together.

### Also included from the 0.1.7 development builds

- **Add a subtitle file** accepts SRT, ASS, SSA and VTT files up to 5 MB. The app can check the timing before saving a separate SRT next to the video. It avoids overwriting existing files and explains failed checks.
- Subtitle searches show progress for the whole selection and the current video, including the current step and estimated time remaining. Waiting videos are counted separately. Stop requests made during a provider search are remembered and the app reports how many videos were left unsearched.
- The Convert window refreshes when a subtitle check finishes. Searching from Convert selects embedding by default. A shortcut on the empty TV Shows page helps add the first TV library.
- Approval deletes the original by default after replacement. **Settings → Originals** can keep it in recovery. The approval controls explain what happens and bulk approval asks for confirmation. Locked originals can be retried at startup.
- The packaged app reported 0.1.7.1. The Windows suite recorded 419 passes and one skip.
