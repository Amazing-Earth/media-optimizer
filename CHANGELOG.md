# Media Optimizer change log

## 0.1.7.8 · Windows release · 19 December 2026

* The running app checks GitHub every 24 hours and catches up on startup. One saved result covers all browser tabs and restarts. The check sends no library or job data.
* A banner shows the new version and links directly to its GitHub release page. A green dot also appears on Upgrade. The dialog shows the last successful check and includes Check now and a daily check preference. Failed checks can be retried manually. Downloads and installation remain manual.

## 0.1.7.7 · Local Windows build · 19 December 2026

* **Upgrade** above the account and version checks the latest public GitHub release when clicked. Newer releases offer notes and, when available, a matching Windows installer. There are no background checks, local installer searches or automatic installs.
* **About** links to Amazing-Earth and the Media Optimizer repository. On narrow screens both controls appear in System Status under Application.
* Install this local build manually to get the new buttons. Older versions have no update check.

## 0.1.7.6 · Local Windows build · 19 December 2026

* Movies opens with a 20% savings filter and sorts by percentage. Change the number or clear it to include unknowns. Your browser remembers the choice. A previous review or rejection for the same file and library profile can supply the last measured size. Other percentages are estimates.
* Removed the savings cutoff from the library and profile editors. The separate minimum file size still applies. Rescan to refresh old eligibility labels. The Movies filter does not change Batch Convert, TV or folder monitoring.
* Any positive estimated saving can now qualify for a batch or an enabled folder watcher. Review automatic settings before upgrading. In manual mode, verified movies and TV episodes wait for approval regardless of savings. Equal or larger results require individual review before replacement. Automatic libraries hold results below their existing replacement permission for review. Separate output and dry run still keep both files.
* History explains earlier minimum-savings rejections. Older discarded outputs cannot be restored by the upgrade. Retry makes a new conversion. A failed integrity check still blocks replacement.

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
- **Build.** Cleared the frontend lint warnings, rebuilt the browser interface and preserved all four version numbers in the Windows executable.

### Validation

The [Windows test report](docs/TEST_PLAN.md#windows-0173) covers 492 passing tests, one Windows privilege skip, a follow-up run of 98 tests, 13 browser pages and two conversions with the packaged app. The installer was built locally. Installation, service upgrades and live network shares remain untested for this build.
