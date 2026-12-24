# Roadmap

## Done in 0.1.0-dev
Library scanning with cache · FFprobe analysis incl. HDR/DV · rules + estimates · persistent queue · HandBrakeCLI conversion with live progress · FFprobe/FFmpeg verification · 5 protection modes · journaled crash-safe replacement · Arr-style web UI (Dashboard, Movies, TV, Libraries, Queue, Review, History, Profiles, Status, Events) · dark/light theme · tests · subtitle sync against the audio (ffsubsync) with review · synced subtitle tracks added during conversion · missing subtitles from OpenSubtitles (untested against the real site) · folder watching with automatic queueing · Radarr, Sonarr, Plex and Jellyfin connections (untested against real servers) · processing settings.

## Next (Part A, in order)
1. Convert image subtitles (PGS/VobSub) to SRT with OCR, so Plex does not re-encode the video to show them. This is the next subtitle feature: until then, the check on the Convert screen can only find a text version, not make one.
2. ~~Custom profiles and HandBrake GUI preset import~~ (done 2026-12-15).
3. HandBrakeCLI/FFmpeg download from official sources with checksum verification.
4. Upgrade checks GitHub releases daily and on demand and links to the GitHub release page as of 0.1.7.8. Installer signing and automatic installation remain future work. See INSTALL.md.
5. Authentication for remote access.
6. Storage targets (auto-queue until free space goal), "GB saved per hour" sorting.
7. SSIM/VMAF sample comparison.

## Ideas for later

Requested on 2026-12-20. The remaining ideas below are unscheduled.

### Review windows on Windows

0.1.7.15 brings the Explorer or player window to the front (`opener.py`). Not yet checked on a real PC, so the test below still applies.

Windows opened from Review could stay minimized. On both **Original** and **Converted**, clicking the blue file path or **Open folder** should bring File Explorer to the front with the correct file selected. Check **Play** as well so the chosen video opens in a visible player. Test with each window closed, minimized and behind the browser. Restore an existing window when possible and leave unrelated windows alone.

### Conversion speed and previews

* **Hardware test refinements.** Compare picture quality as well as speed and size. Compare one split-frame conversion with multiple simultaneous jobs. Offer a retest when the GPU, driver or encoder changes. Show which queue step uses the processor and why.
* **Direct FFmpeg conversion.** Compare with HandBrake under equivalent settings, including audio, subtitles, chapters, HDR and Dolby Vision preservation. Measure total time through verification and saving.
* **Verification coverage.** Compare CPU and GPU error detection on more kinds of damaged generated clips beyond the existing truncation check. Keep all safety checks and the CPU fallback.
* **Preview and size estimate.** Partly done: 0.1.7.16 tests three short clips before converting and skips videos that would save under 5%; 0.1.7.17–0.1.7.18 sample two clips in the background and show the estimated size and time on Movies and TV. Still open: a side-by-side picture comparison before queuing. The original idea: try several short samples from different parts of the video with the selected profile. Show a side-by-side comparison, estimated final size and savings before queuing. Warn if the result may grow. Leave the decision to the user, even for 1% savings.

References for later testing include [NVIDIA split-frame settings](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/ffmpeg-with-nvidia-gpu/index.html), [ZVideoConverter previews](https://github.com/TheHolyOneZ/ZVideoConverter) and [Shutter Encoder hardware options](https://www.shutterencoder.com/documentation/).

## Backlog
* OpenSubtitles: untested against the real API. The app needs a key of its own first: see [OPENSUBTITLES.md](OPENSUBTITLES.md). The feature stays off by default.

## Later
Distributed workers · macOS.

## Dolby Vision and HDR10+: what is left

Profile 8.1 with HDR10+ is kept (see ARCHITECTURE.md). Not tested: profile 7 from discs, which becomes 8.1, profile 8.4, and graphics cards other than NVIDIA. Possible later: AV1 and smaller pictures with a graphics card, and noticing HDR10+ during the scan.
