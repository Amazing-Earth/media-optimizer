"""Background sample tester: measure real output size and encoding speed per file & profile.

Runs low-priority 2×10-second HandBrakeCLI encodes (at 25% and 70% into the video)
on library load and new file arrivals, caching results on ``media_files`` so the UI
shows real predicted sizes and estimated conversion times without delaying conversions.

Hardware-aware behavior:
- ``auto`` (default): bulk-samples libraries that use a verified GPU encoder, while
  CPU-only libraries sample individual new arrivals (and otherwise test right before
  converting so initial scans stay light).
- ``scan``: bulk-samples all libraries, including CPU-only ones.
- ``before_convert``: skips background sampling and tests right before converting.
- ``off``: formula estimates only, no sample encoding.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from . import converted, longpaths, paths, profiles, rules, tracks
from .db import Database
from .engines import dynamic_hdr, handbrake
from .engines.ffprobe import AudioTrack, MediaInfo, ProbeError, SubtitleTrack, probe
from .scanner import PIPELINE_STATUSES
from .worker import WorkerPool, _remove, _terminate

IDLE_WAIT_SECONDS = 5.0
BUSY_WAIT_SECONDS = 3.0
CLIP_TIMEOUT_SECONDS = 600


def _info_from_media(media: dict, ffprobe_path: str | None) -> MediaInfo:
    """Build MediaInfo from cached probe_json when available, else probe the file."""
    raw = media.get("probe_json")
    if raw:
        try:
            d = json.loads(raw)
            return MediaInfo(
                container=d.get("container") or media.get("container"),
                duration_s=d.get("duration_s") or media.get("duration_s"),
                bitrate=d.get("bitrate") or media.get("bitrate"),
                size_bytes=d.get("size_bytes") or media.get("size_bytes"),
                video_codec=d.get("video_codec") or media.get("video_codec"),
                width=d.get("width") or media.get("width"),
                height=d.get("height") or media.get("height"),
                fps=d.get("fps") or media.get("fps"),
                bit_depth=d.get("bit_depth") or media.get("bit_depth"),
                pix_fmt=d.get("pix_fmt") or media.get("pix_fmt"),
                color_transfer=d.get("color_transfer"),
                color_primaries=d.get("color_primaries"),
                hdr=d.get("hdr") or media.get("hdr"),
                audio=[AudioTrack(**a) for a in d.get("audio", [])],
                subtitles=[SubtitleTrack(**s) for s in d.get("subtitles", [])],
                chapter_count=d.get("chapter_count") or 0,
                video_stream_count=d.get("video_stream_count") or 0,
            )
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    info, _ = probe(media["path"], ffprobe_path)
    return info


class _Yielded(Exception):
    """Sampling paused/yielded mid-file; leave DB untouched so it retries later."""


def _parse_live_fps(stdout_text: str) -> float | None:
    """Return the latest positive average/live fps from HandBrake stdout progress lines."""
    best: float | None = None
    for line in (stdout_text or "").replace("\r", "\n").splitlines():
        p = handbrake.parse_progress(line)
        if not p:
            continue
        if p.avg_fps and p.avg_fps > 0:
            best = p.avg_fps
        elif p.fps and p.fps > 0 and best is None:
            best = p.fps
    return best


class LibrarySampler:
    def __init__(self, db: Database, pool: WorkerPool, ffprobe_path: str | None = None,
                 is_busy: Callable[[], bool] | None = None):
        self.db = db
        self.pool = pool
        self.ffprobe_path = ffprobe_path
        self._is_busy = is_busy or (lambda: False)
        self.work_dir = pool.work_dir / "samples"
        self._stop = threading.Event()
        self._wake = threading.Event()
        self.paused = threading.Event()
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._current: dict | None = None
        self._priority: list[int] = []

    # ---- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        self.work_dir.mkdir(parents=True, exist_ok=True)
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="sampler")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        with self._lock:
            p = self._proc
        if p:
            _terminate(p)
        if self._thread:
            self._thread.join(timeout=10)
        shutil.rmtree(self.work_dir, ignore_errors=True)

    def wake(self, media_id: int | None = None) -> None:
        if media_id is not None:
            with self._lock:
                if media_id in self._priority:
                    self._priority.remove(media_id)
                self._priority.insert(0, media_id)
        self._wake.set()

    def pause(self, paused: bool) -> None:
        if paused:
            self.paused.set()
            with self._lock:
                p = self._proc
            if p:
                _terminate(p)
        else:
            self.paused.clear()
            self._wake.set()

    # ---- policy ------------------------------------------------------------
    def _mode(self) -> str:
        val = self.pool.setting("sample_check", "auto")
        return val if val in handbrake.SAMPLE_MODES else "auto"

    def _library_enabled(self, lib: dict, mode: str) -> tuple[str, str, str] | None:
        """Return (scope, encoder, worker_type) or None if background sampling is off.

        ``scope`` is ``"all"`` (bulk scan + new arrivals) or ``"arrivals_only"``.
        """
        if mode in ("off", "before_convert") or not lib.get("enabled"):
            return None
        try:
            prof = profiles.get(lib["profile"], self.db)
        except KeyError:
            return None
        if not prof.get("convert", True):
            return None
        hb = self.pool.hb
        if not hb:
            return None
        verified = self.pool.setting("verified_hw_encoders", [])
        enc, wtype = profiles.choose_encoder(prof, lib["hardware"], verified, hb.encoders)
        if mode == "auto" and wtype != "gpu":
            return "arrivals_only", enc, wtype
        return "all", enc, wtype

    def _should_yield(self) -> bool:
        if (self._stop.is_set() or self.paused.is_set() or self.pool.paused.is_set()
                or bool(self.pool.held) or not self.pool.hb or self._is_busy()):
            return True
        return bool(self.db.one(
            "SELECT 1 FROM jobs WHERE status IN ('preparing','converting','verifying','replacing') LIMIT 1"))

    def _label(self, media: dict) -> str:
        if media.get("series") and media.get("season") is not None and media.get("episode") is not None:
            return f"{media['series']} S{media['season']:02}E{media['episode']:02}"
        return media.get("title") or media.get("series") or Path(media["path"]).stem

    # ---- loop --------------------------------------------------------------
    def _loop(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            if self._should_yield():
                self._wake.wait(BUSY_WAIT_SECONDS)
                continue
            cand = self._next_candidate()
            if not cand:
                self._wake.wait(IDLE_WAIT_SECONDS)
                continue
            media, lib, prof, enc = cand
            try:
                self._sample_media(media, lib, prof, enc, respect_yield=True)
            except _Yielded:
                self._wake.wait(BUSY_WAIT_SECONDS)
            except Exception as e:
                self.db.event("warning", "sampler", f"Could not sample {self._label(media)}: {e}"[:500])

    def _eligible_sql(self) -> str:
        return (
            "library_id=? AND missing=0 AND probe_error IS NULL "
            f"AND duration_s >= {handbrake.SAMPLE_MIN_DURATION_S} "
            "AND status NOT IN ('queued','preparing','converting','verifying',"
            "'review_required','replacing','completed') "
            "AND converted_at IS NULL AND converted_copy=0 AND keep_as_is=0 AND size_bytes >= ? "
            "AND (sample_profile IS NULL OR sample_profile <> ? "
            "OR (sample_size_bytes IS NULL AND sample_error IS NULL))"
        )

    def _next_candidate(self) -> tuple[dict, dict, dict, str] | None:
        mode = self._mode()
        if mode in ("off", "before_convert"):
            return None
        # 1. Priority queue: newly arrived files jump to the front (even on CPU libraries in auto mode).
        while True:
            with self._lock:
                mid = self._priority.pop(0) if self._priority else None
            if mid is None:
                break
            media = self.db.one("SELECT * FROM media_files WHERE id=? AND missing=0", (mid,))
            if not media or media["probe_error"] or (media["duration_s"] or 0) < handbrake.SAMPLE_MIN_DURATION_S:
                continue
            if (media["status"] in PIPELINE_STATUSES or media["converted_at"] or media["converted_copy"]
                    or media["keep_as_is"]):
                continue
            lib = self.db.one("SELECT * FROM libraries WHERE id=?", (media["library_id"],))
            if not lib or not self._library_enabled(lib, mode):
                continue
            if media["size_bytes"] < lib["min_size_bytes"]:
                continue
            if (media["sample_profile"] == lib["profile"]
                    and (media["sample_size_bytes"] is not None or media["sample_error"] is not None)):
                continue
            prof = profiles.get(lib["profile"], self.db)
            _, enc, _ = self._library_enabled(lib, mode)
            hb = self.pool.hb
            if not hb:
                return None
            enc, _ = profiles.choose_encoder(prof, lib["hardware"],
                                             self.pool.setting("verified_hw_encoders", []), hb.encoders)
            if self._mark_if_conflict(media, prof, enc):
                continue
            return media, lib, prof, enc

        # 2. Bulk sweep across enabled libraries in "all" scope.
        for lib in self.db.query("SELECT * FROM libraries WHERE enabled=1 ORDER BY id"):
            pol = self._library_enabled(lib, mode)
            if not pol or pol[0] != "all":
                continue
            _, enc, _ = pol
            prof = profiles.get(lib["profile"], self.db)
            rows = self.db.query(
                f"SELECT * FROM media_files WHERE {self._eligible_sql()} "
                "ORDER BY arrived DESC, size_bytes DESC LIMIT 5",
                (lib["id"], lib["min_size_bytes"], prof["key"]))
            for media in rows:
                if self._mark_if_conflict(media, prof, enc):
                    continue
                return media, lib, prof, enc
        return None

    def _mark_if_conflict(self, media: dict, prof: dict, enc: str) -> bool:
        """Skip files that cannot be converted with this profile so we never spin on them."""
        if (media.get("hdr") or prof.get("requires_10bit")) and not any(b in enc for b in ("10bit", "12bit")):
            self._record_error(media["id"], prof["key"], "skipped_conflict")
            return True
        if media.get("hdr") == "DV":
            self._record_error(media["id"], prof["key"], "skipped_conflict")
            return True
        if converted.describe(media, converted.suffix(self.db)):
            self._record_error(media["id"], prof["key"], "skipped_conflict")
            return True
        if self.pool.hb and self.pool.hb.encoders and enc not in self.pool.hb.encoders:
            self._record_error(media["id"], prof["key"], "skipped_conflict")
            return True
        _, subs = rules._tracks(media)
        if tracks.conflict(prof, media.get("hdr"), subs):
            self._record_error(media["id"], prof["key"], "skipped_conflict")
            return True
        return False

    def _record_error(self, media_id: int, profile_key: str, error: str) -> None:
        self.db.execute(
            "UPDATE media_files SET sample_profile=?, sample_size_bytes=NULL, sample_fps=NULL, "
            "sample_at=datetime('now'), sample_error=? WHERE id=?",
            (profile_key, error[:300], media_id),
        )

    # ---- execution ---------------------------------------------------------
    def sample_one(self, media_id: int, respect_yield: bool = False) -> dict | None:
        """Sample a single media file synchronously using its library's profile."""
        media = self.db.one("SELECT * FROM media_files WHERE id=? AND missing=0", (media_id,))
        if not media or media["probe_error"] or (media["duration_s"] or 0) < handbrake.SAMPLE_MIN_DURATION_S:
            return None
        if media["status"] in PIPELINE_STATUSES or media["converted_at"] or media["converted_copy"]:
            return None
        lib = self.db.one("SELECT * FROM libraries WHERE id=?", (media["library_id"],))
        hb = self.pool.hb
        if not lib or not hb or media["size_bytes"] < lib["min_size_bytes"]:
            return None
        try:
            prof = profiles.get(lib["profile"], self.db)
        except KeyError:
            return None
        if not prof.get("convert", True):
            return None
        verified = self.pool.setting("verified_hw_encoders", [])
        enc, _ = profiles.choose_encoder(prof, lib["hardware"], verified, hb.encoders)
        if self._mark_if_conflict(media, prof, enc):
            return None
        return self._sample_media(media, lib, prof, enc, respect_yield=respect_yield)

    def _run_clip(self, cmd: list[str], respect_yield: bool) -> tuple[str, str]:
        kwargs: dict = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
        if sys.platform == "win32":
            kwargs["creationflags"] = 0x00004000 | 0x08000000  # BELOW_NORMAL_PRIORITY | CREATE_NO_WINDOW
        else:
            kwargs["preexec_fn"] = lambda: os.nice(10)
        proc = subprocess.Popen(cmd, **kwargs)
        with self._lock:
            self._proc = proc
            stop = self._stop.is_set() or (respect_yield and self.paused.is_set())
        if stop:
            _terminate(proc)
        try:
            try:
                stdout, stderr = proc.communicate(timeout=CLIP_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired as e:
                _terminate(proc)
                with contextlib.suppress(Exception):
                    proc.communicate(timeout=5)
                raise RuntimeError(f"sample clip timed out after {CLIP_TIMEOUT_SECONDS}s") from e
        finally:
            with self._lock:
                if self._proc is proc:
                    self._proc = None
        if self._stop.is_set() or (respect_yield and self._should_yield()):
            raise _Yielded()
        out = (stdout or b"").decode(errors="replace")
        err = (stderr or b"").decode(errors="replace")
        if proc.returncode != 0:
            raise RuntimeError(f"HandBrakeCLI exited with code {proc.returncode}: {err.strip()[-400:]}")
        return out, err

    def _sample_media(self, media: dict, lib: dict, prof: dict, enc: str,
                      respect_yield: bool = True) -> dict | None:
        mid = media["id"]
        src = media["path"]
        paths.ensure_within(src, lib["root_path"])
        if not os.path.isfile(src):
            return None
        st = os.stat(src)
        if st.st_size != media["size_bytes"] or st.st_mtime_ns != media["mtime_ns"]:
            return None
        hb = self.pool.hb
        if not hb:
            return None
        sample_dir = self.work_dir / f"sample-{mid}"
        sample_dir.mkdir(parents=True, exist_ok=True)
        ext = ".mp4" if prof.get("container") == "av_mp4" else ".mkv"
        clip_s = handbrake.SAMPLE_CLIP_SECONDS
        samples: list[tuple[int, float]] = []
        fps_values: list[float] = []
        try:
            src_info = _info_from_media(media, self.ffprobe_path)
            dur = float(src_info.duration_s or media["duration_s"] or 0)
            starts = handbrake.sample_positions(dur)
            if not starts:
                return None
            dyn = dynamic_hdr.plan(prof, enc, src_info, dynamic_hdr.read(src, self.ffprobe_path)
                                   if src_info.hdr else dynamic_hdr.Dynamic())
            verified = self.pool.setting("verified_hw_encoders", [])
            cur_decoder = handbrake.choose_decoder(prof, enc, verified, self.pool.setting("hw_decoding", {}),
                                                   "HDR10+" if dyn.found.plus else src_info.hdr)
            if dyn.how == "encoder" or (dyn.found.dv_profile not in (None, 8)
                                        and not (dyn.found.dv_profile == 7 and cur_decoder == "nvdec")):
                cur_decoder = None
            cur_split = handbrake.choose_split_encode(
                enc, src_info, prof, self.pool.setting("hw_split_encode", {}),
                self.pool.setting("split_encode", "auto"), int(self.pool.setting("gpu_workers", 1)))

            title = self._label(media)
            for idx, start_s in enumerate(starts, 1):
                if self._stop.is_set() or (respect_yield and self._should_yield()):
                    raise _Yielded()
                with self._lock:
                    self._current = {
                        "library_id": lib["id"], "media_id": mid, "title": title,
                        "clip": idx, "clips": len(starts),
                    }
                clip_out = sample_dir / f"clip-{idx}{ext}"
                _remove(clip_out)

                def run_one(dec: str | None, split: bool, out_path: Path = clip_out,
                            start: int = start_s) -> tuple[str, str]:
                    with longpaths.for_tool(src) as hb_src:  # HandBrake cannot open paths over 260 characters
                        cmd = handbrake.build_command(
                            hb.path, hb_src, str(out_path), prof, enc, src_info, dec,
                            dynamic_hdr=not dyn.found or dyn.how == "encoder",
                            split_encode=split, sample=(start, clip_s))
                        res = self._run_clip(cmd, respect_yield=respect_yield)
                    return res if isinstance(res, tuple) else ("", res)

                started = time.monotonic()
                try:
                    stdout, stderr = run_one(cur_decoder, cur_split)
                except _Yielded:
                    raise
                except RuntimeError:
                    if cur_split:
                        _remove(clip_out)
                        try:
                            stdout, stderr = run_one(cur_decoder, False)
                            cur_split = False
                        except _Yielded:
                            raise
                        except RuntimeError:
                            if not cur_decoder:
                                raise
                            _remove(clip_out)
                            stdout, stderr = run_one(None, False)
                            cur_decoder, cur_split = None, False
                    elif cur_decoder:
                        _remove(clip_out)
                        stdout, stderr = run_one(None, False)
                        cur_decoder = None
                    else:
                        raise
                elapsed = max(time.monotonic() - started, 0.1)
                if not clip_out.exists() or clip_out.stat().st_size == 0:
                    raise RuntimeError("sample clip produced no output")
                clip_dur = float(clip_s)
                with contextlib.suppress(ProbeError, OSError):
                    clip_info, _ = probe(str(clip_out), self.ffprobe_path)
                    if clip_info.duration_s and clip_info.duration_s > 0:
                        clip_dur = clip_info.duration_s
                samples.append((clip_out.stat().st_size, clip_dur))
                fps = _parse_live_fps(stdout) or handbrake.parse_average_fps(stderr)
                if fps is None:
                    fps = round(clip_dur * (src_info.fps or 24.0) / elapsed, 1)
                if fps and fps > 0:
                    fps_values.append(fps)
                _remove(clip_out)

            predicted = handbrake.predict_size_from_samples(samples, dur)
            if predicted is None:
                raise RuntimeError("sample produced no size prediction")
            avg_fps = round(sum(fps_values) / len(fps_values), 1) if fps_values else None
            self._save_result(media, lib, prof, predicted, avg_fps)
            return {"media_id": mid, "predicted_bytes": predicted, "fps": avg_fps}
        except _Yielded:
            raise
        except Exception as e:
            self._record_error(mid, prof["key"], str(e))
            return None
        finally:
            with self._lock:
                self._current = None
            shutil.rmtree(sample_dir, ignore_errors=True)

    def _save_result(self, media: dict, lib: dict, prof: dict, predicted: int, avg_fps: float | None) -> None:
        fresh = self.db.one("SELECT * FROM media_files WHERE id=?", (media["id"],))
        if not fresh or fresh["size_bytes"] != media["size_bytes"] or fresh["mtime_ns"] != media["mtime_ns"]:
            return
        with self.db.tx():
            self.db.execute(
                "UPDATE media_files SET sample_profile=?, sample_size_bytes=?, sample_fps=?, "
                "sample_at=datetime('now'), sample_error=NULL, est_size_bytes=? WHERE id=?",
                (prof["key"], predicted, avg_fps, predicted, media["id"]),
            )
            if fresh["status"] in PIPELINE_STATUSES:
                return
            d = rules.evaluate(fresh, lib, prof, converted.suffix(self.db))
            if d.status == "review_required" or d.kind in (
                    "no_convert", "converted", "small_file", "unreadable", "dolby_vision", "profile"):
                status = d.status if d.status != "review_required" else "needs_review"
            elif predicted >= fresh["size_bytes"] * (1 - handbrake.SAMPLE_MIN_SAVINGS_RATIO):
                status = "skipped"
            else:
                status = "eligible"
            self.db.execute("UPDATE media_files SET status=? WHERE id=?", (status, media["id"]))

    # ---- status ------------------------------------------------------------
    def status(self) -> dict:
        mode = self._mode()
        with self._lock:
            current = dict(self._current) if self._current else None
        libs_out = []
        for lib in self.db.query("SELECT * FROM libraries ORDER BY name"):
            pol = self._library_enabled(lib, mode)
            scope = pol[0] if pol else "off"
            row = self.db.one(
                "SELECT "
                "COUNT(*) AS total, "
                "COALESCE(SUM(CASE WHEN sample_profile=? AND (sample_size_bytes IS NOT NULL "
                "  OR sample_error IS NOT NULL) THEN 1 ELSE 0 END), 0) AS sampled, "
                "COALESCE(SUM(CASE WHEN (sample_profile IS NULL OR sample_profile <> ? "
                "  OR (sample_size_bytes IS NULL AND sample_error IS NULL)) THEN 1 ELSE 0 END), 0) AS pending "
                "FROM media_files WHERE library_id=? AND missing=0 AND probe_error IS NULL "
                f"AND duration_s >= {handbrake.SAMPLE_MIN_DURATION_S} "
                "AND status NOT IN ('queued','preparing','converting','verifying',"
                "'review_required','replacing','completed') "
                "AND converted_at IS NULL AND converted_copy=0 AND keep_as_is=0 AND size_bytes >= ?",
                (lib["profile"], lib["profile"], lib["id"], lib["min_size_bytes"]))
            libs_out.append({
                "library_id": lib["id"],
                "name": lib["name"],
                "active_mode": scope,
                "total": row["total"] if row else 0,
                "sampled": row["sampled"] if row else 0,
                "pending": (row["pending"] if row else 0) if scope == "all" else 0,
            })
        return {
            "running": current is not None,
            "paused": self.paused.is_set(),
            "mode": mode,
            "current": current,
            "libraries": libs_out,
        }
