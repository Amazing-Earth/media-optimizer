#!/usr/bin/env python3
"""Generate a synthetic test library with FFmpeg. Never use real media for development tests.

Usage: python scripts/make_test_media.py <output-dir> [--seconds 8]

Creates:
  Movies/Test Movie (2020)/Test Movie (2020).mkv      H.264, high bitrate, 2 audio, subs, chapters
  Movies/Big Buck Test (2019)/Big Buck Test (2019).mp4 H.264, 1 audio
  Movies/HDR Sample (2021)/HDR Sample (2021).mkv     HEVC 10-bit tagged HDR10 (PQ/BT.2020)
  Movies/Broken (2018)/Broken (2018).mkv             truncated, unreadable
  Movies/Downloading (2022)/Downloading.mkv.part     incomplete download (must be ignored)
  TV/Test Show/Season 01/Test Show - S01E01 - Pilot.mkv, S01E02
  Subtitles/...                                       2-minute clips with voice-like bursts at irregular times:
    Late Subs (2024)      sidecar .en.srt shown 2.5 s late
    Good Subs (2024)      sidecar .en.srt with correct timing
    Wrong Subs (2024)     sidecar .en.srt that belongs to something else
    Embedded Subs (2024)  no sidecar; text track inside the MKV shown 2.5 s late
"""

from __future__ import annotations

import argparse
import random
import subprocess
import sys
import tempfile
from pathlib import Path


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def make(out: Path, seconds: int, size: str = "1280x720", codec: str = "libx264", crf: str = "8",
         audio: int = 1, subs: bool = False, chapters: bool = False, hdr: bool = False) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    inputs = ["-f", "lavfi", "-i", f"testsrc2=size={size}:rate=24:duration={seconds}"]
    maps = ["-map", "0:v"]
    idx = 1
    for a in range(audio):
        inputs += ["-f", "lavfi", "-i", f"sine=frequency={440 + 220 * a}:duration={seconds}"]
        maps += ["-map", f"{idx}:a"]
        idx += 1
    tmp = Path(tempfile.mkdtemp())
    if subs:
        srt = tmp / "s.srt"
        srt.write_text("1\n00:00:01,000 --> 00:00:03,000\nHello test\n\n2\n00:00:04,000 --> 00:00:06,000\n"
                       "Second line\n", encoding="utf-8")
        inputs += ["-i", str(srt)]
        maps += ["-map", f"{idx}:s"]
        idx += 1
    meta_idx = None
    if chapters:
        meta = tmp / "meta.txt"
        half = seconds * 500
        meta.write_text(f";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND={half}\ntitle=One\n"
                        f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={half}\nEND={seconds * 1000}\ntitle=Two\n",
                        encoding="utf-8")
        inputs += ["-i", str(meta)]
        meta_idx = idx
    args = [*inputs, *maps]
    if meta_idx is not None:
        args += ["-map_metadata", str(meta_idx), "-map_chapters", str(meta_idx)]
    args += ["-c:v", codec, "-crf", crf, "-preset", "ultrafast"]
    if hdr:
        # Tag the frames too: FFmpeg 9 ignores the output options below for transfer/primaries, so the
        # MKV header would lack them and HandBrake would treat the sample as BT.709.
        args += ["-vf", "setparams=color_primaries=bt2020:color_trc=smpte2084:colorspace=bt2020nc"]
        args += ["-pix_fmt", "yuv420p10le", "-color_primaries", "bt2020", "-color_trc", "smpte2084",
                 "-colorspace", "bt2020nc",
                 "-x265-params", "hdr10=1:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc:"
                 "master-display=G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,1):"
                 "max-cll=1000,400:log-level=error"]
    args += ["-c:a", "ac3", "-b:a", "384k"]
    for a in range(audio):
        args += [f"-metadata:s:a:{a}", f"language={'eng' if a == 0 else 'fra'}"]
    if subs:
        args += ["-c:s", "srt" if out.suffix == ".mkv" else "mov_text", "-metadata:s:s:0", "language=eng"]
    ff(*args, str(out))


SPEECH_SECONDS = 120


def burst_times(seed: int, total: int = SPEECH_SECONDS) -> list[tuple[float, float]]:
    """Irregular on/off times, the same for a given seed."""
    rnd, t, out = random.Random(seed), 2.0, []
    while t < total - 5:
        length = rnd.uniform(0.8, 3.2)
        out.append((round(t, 2), round(t + length, 2)))
        t += length + rnd.uniform(0.5, 4.5)
    return out


def srt_text(times: list[tuple[float, float]], offset: float = 0) -> str:
    def stamp(s: float) -> str:
        ms = round((s + offset) * 1000)
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    return "".join(f"{i}\n{stamp(a)} --> {stamp(b)}\nLine {i}\n\n" for i, (a, b) in enumerate(times, 1))


def make_subtitle_clips(root: Path) -> None:
    times = burst_times(1)
    gate = "+".join(f"between(t,{a},{b})" for a, b in times)
    # A 140 Hz voice-like tone with harmonics and a syllable-rate wobble.
    parts = ((140, 1), (280, 1), (560, .9), (700, .8), (1120, .5), (2240, .4))
    tone = "+".join(f"{v}*sin(2*PI*{f}*t)" for f, v in parts)
    tmp = Path(tempfile.mkdtemp())
    base, late = tmp / "base.mkv", tmp / "late.srt"
    ff("-f", "lavfi", "-i", f"testsrc2=size=320x180:rate=10:duration={SPEECH_SECONDS}",
       "-f", "lavfi", "-i", f"aevalsrc='0.18*({tone})*(.6+.4*sin(2*PI*5*t))*({gate})':s=48000:d={SPEECH_SECONDS}",
       "-c:v", "libx264", "-crf", "8", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "ac3", "-b:a", "192k",
       "-metadata:s:a:0", "language=eng", str(base))
    late.write_text(srt_text(times, 2.5), encoding="utf-8")
    for name, text in (("Late Subs", srt_text(times, 2.5)), ("Good Subs", srt_text(times)),
                       ("Wrong Subs", srt_text(burst_times(99))), ("Embedded Subs", None)):
        folder = root / f"{name} (2024)"
        folder.mkdir(parents=True, exist_ok=True)
        video = folder / f"{name} (2024).mkv"
        if text is None:
            ff("-i", str(base), "-i", str(late), "-map", "0", "-map", "1", "-c", "copy", "-c:s", "srt",
               "-metadata:s:s:0", "language=eng", str(video))
        else:
            video.write_bytes(base.read_bytes())
            (folder / f"{name} (2024).en.srt").write_text(text, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--seconds", type=int, default=8)
    a = ap.parse_args()
    root = Path(a.out)
    s = a.seconds
    make(root / "Movies/Test Movie (2020)/Test Movie (2020).mkv", s, audio=2, subs=True, chapters=True)
    make(root / "Movies/Big Buck Test (2019)/Big Buck Test (2019).mp4", s)
    make(root / "Movies/HDR Sample (2021)/HDR Sample (2021).mkv", s, codec="libx265", crf="10", hdr=True)
    broken = root / "Movies/Broken (2018)/Broken (2018).mkv"
    make(broken, s)
    data = broken.read_bytes()
    broken.write_bytes(data[:2048])
    part = root / "Movies/Downloading (2022)/Downloading.mkv.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(b"\0" * 1024)
    for ep, name in ((1, "Pilot"), (2, "Second")):
        make(root / f"TV/Test Show/Season 01/Test Show - S01E0{ep} - {name}.mkv", s, audio=1)
    make_subtitle_clips(root / "Subtitles")
    print(f"Test library written to {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
