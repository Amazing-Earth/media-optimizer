# Quality profiles

A profile decides how videos are converted. Each library uses one; change it on the Libraries page. Built-in profiles cannot be edited, but *Duplicate* makes a copy that can.

## Encoding

* **Format:** H.265 (default), AV1 (smaller, but older devices cannot play it) or H.264 (plays everywhere, 8-bit only, no HDR).
* **Encode on:** Automatic uses a graphics card that has passed the test on the Settings page, otherwise the processor. A named graphics encoder that has not passed falls back to the processor.
* **Quality:** constant quality, with one value for the processor (RF) and one for the graphics card (CQ). Lower is better. The scales differ between formats and encoders.
* **Speed:** slower makes a better picture for the same size. Slowest is veryslow on the processor and p7 on an NVIDIA card; Fastest is veryfast and p1.
* **Largest picture size:** larger videos shrink in both directions to fit, smaller ones stay as they are. 1080p means at most 1920 × 1080. *Choose the width* sets another width, and the height follows.
* **HDR** needs 10-bit. An 8-bit profile leaves HDR videos alone. A conversion that loses HDR fails the check, and the original stays.
* **Frame rate** is always kept.
* **MP4** cannot hold Blu-ray or DVD picture subtitles. Videos with them are set aside for review. Synced subtitle tracks are added to MKV files only.

## Decoding

* **Automatic:** the graphics card reads the video if it also encodes it, and the Settings page test found that at least 15% faster on this computer. HDR10+ always uses the processor, because graphics decoding of it has not been tested.
* **Graphics card:** tried first. If HandBrake fails, the conversion starts again with the processor.
* **Processor:** always the processor.

Until the test has been run, Automatic means the processor. Upgraded installations need to run it once more.

Measured on 2026-12-15 with a generated 4K 10-bit H.265 clip (60 Mbit/s) on an RTX 4090, HandBrake 1.11.2:

| Encoder | Processor decoding | Graphics card decoding |
|---|---|---|
| nvenc_h265_10bit | 63 fps | 134 fps |
| nvenc_av1_10bit | 56–63 fps | 132 fps |
| x265_10bit (processor) | 11.6 fps | 11.6 fps |

A complete conversion job of a two-minute 4K clip encoded at 55 fps before and 129 fps after. Real films may differ. HDR10 colour and brightness information was the same with both.

## Sound and subtitles

* *Shrink lossless tracks* converts TrueHD, DTS-HD, FLAC, ALAC and PCM to E-AC3 or AAC, 5.1 at most. Other tracks are copied. Stereo and mono use at most 256 kbit/s.
* Language lists leave other languages out. Tracks without a language stay. If no audio track matches, all audio stays.
* The original still has every track until the replacement is approved, and afterwards in the recovery folder if that is kept.

## Custom settings for one conversion

*Custom…* at the bottom of the Quality list on the Convert screen opens the same settings for that conversion only. They start from what was chosen before, and the estimate follows each change. Only graphics encoders that passed the test are offered, and HDR videos keep 10-bit. *Save as a quality profile* keeps the settings under a name. Without that they stay with the job, so retrying it uses them again.

## Changing a profile

Waiting conversions use the new settings when they start. Files already optimized with the profile are not converted again. A profile cannot be deleted while a library or a waiting conversion uses it.

## Importing from HandBrake

In HandBrake, export a preset as a `.json` file, then choose *Import from HandBrake*. The settings open in the editor with a list of everything that differs; nothing is saved until you save. Fixed bitrates, picture filters, frame rate limits, burned-in subtitles and extra encoder options are not taken over.

## Estimates

Sizes shown before a conversion are rough. They use the format, quality, speed, picture size and sound of the profile. With Automatic encoding, they use the processor's quality value.
