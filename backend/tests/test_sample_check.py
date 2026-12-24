"""Tests for the fixed static size estimator and pre-encode 3-clip sample size check."""
from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import HAVE_ENGINES

from mediaopt import batch, jobs, profiles, rules, sampler, scanner, subtracks, watcher
from mediaopt.db import Database
from mediaopt.engines import dynamic_hdr, handbrake, verify
from mediaopt.engines.ffprobe import AudioTrack, MediaInfo, probe
from mediaopt.worker import WorkerPool

needs_engines = pytest.mark.skipif(not HAVE_ENGINES, reason="engines not installed")


# ---- 1. Static size estimator ----------------------------------------------
def test_estimator_catches_already_compressed_hevc_and_h264():
    lib = {"min_size_bytes": 0, "min_savings_pct": 20}
    max_q = profiles.get("maximum_quality")

    # ~10.5 GB 4K HEVC x265 re-encode (already tightly compressed)
    pikachu = {
        "size_bytes": int(10.5 * 2**30), "duration_s": 6240, "width": 3840, "height": 2160,
        "fps": 23.976, "video_codec": "hevc", "audio_codecs": "aac", "path": "pikachu.mkv",
    }
    d_pika = rules.evaluate(pikachu, lib, max_q)
    assert not d_pika.eligible
    assert d_pika.status == "skipped" and d_pika.kind == "small_gain"

    # ~80.8 GB 4K HEVC remux (lots of room to shrink)
    monkeys = {
        "size_bytes": int(80.8 * 2**30), "duration_s": 7740, "width": 3840, "height": 2160,
        "fps": 23.976, "video_codec": "hevc", "audio_codecs": "truehd,ac3", "path": "monkeys.mkv",
    }
    d_monk = rules.evaluate(monkeys, lib, max_q)
    assert d_monk.eligible and d_monk.est_size_bytes < monkeys["size_bytes"]

    # Already-small 720p H.264 below maximum_quality target bitrate
    small_h264 = {
        "size_bytes": int(1.4 * 10**9), "duration_s": 6540, "width": 1280, "height": 720,
        "fps": 23.976, "video_codec": "h264", "audio_codecs": "aac,aac", "path": "small.mp4",
    }
    d_small = rules.evaluate(small_h264, lib, max_q)
    assert not d_small.eligible and d_small.kind == "small_gain"

    # Normal generous 720p H.264 above target bitrate
    big_h264 = {**small_h264, "size_bytes": int(5.0 * 10**9)}
    assert rules.evaluate(big_h264, lib, max_q).eligible


# ---- 2. HandBrake sample command & prediction helpers ----------------------
def test_build_command_sample_omits_subtitles_and_chapters():
    info = MediaInfo(
        width=1920, height=1080, fps=24.0, duration_s=7200.0, video_codec="h264",
        audio=[AudioTrack("ac3", None, 6, "eng", True)],
    )
    cmd = handbrake.build_command(
        "HandBrakeCLI", "in.mkv", "out.mkv", profiles.get("balanced"), "x265_10bit",
        info=info, sample=(120, 10),
    )
    assert "--start-at" in cmd and cmd[cmd.index("--start-at") + 1] == "seconds:120"
    assert "--stop-at" in cmd and cmd[cmd.index("--stop-at") + 1] == "seconds:10"
    assert "--subtitle" in cmd and cmd[cmd.index("--subtitle") + 1] == "none"
    assert "--all-subtitles" not in cmd
    assert "--markers" not in cmd


def test_predict_size_from_samples():
    # Three 10s clips totalling 30 MB -> 1 MB/s -> 3600s movie = 3.6 GB
    assert handbrake.predict_size_from_samples(
        [(10_000_000, 10.0), (12_000_000, 10.0), (8_000_000, 10.0)], 3600.0
    ) == 3_600_000_000
    assert handbrake.predict_size_from_samples([], 3600.0) is None
    assert handbrake.predict_size_from_samples([(0, 10.0)], 3600.0) is None
    assert handbrake.predict_size_from_samples([(1000, 10.0)], 0.0) is None


# ---- 3. Worker sample check, scanner, batch, retry -------------------------
def _setup_worker(tmp_path: Path, monkeypatch, duration_s: float = 3600.0, src_bytes: bytes = b"x" * 10_000):
    data_dir = tmp_path / "data"
    lib_dir = tmp_path / "lib"
    data_dir.mkdir(parents=True)
    lib_dir.mkdir(parents=True)
    src = lib_dir / "Movie (2020).mkv"
    src.write_bytes(src_bytes)
    st = os.stat(src)

    db = Database(data_dir / "mediaopt.db")
    lib_id = db.execute(
        "INSERT INTO libraries(name, kind, root_path, profile, protection_mode, add_synced_subtitles) "
        "VALUES ('Movies', 'movies', ?, 'maximum_quality', 'dry_run', 0)",
        (str(lib_dir),),
    ).lastrowid
    mid = db.execute(
        "INSERT INTO media_files(library_id, path, rel_path, size_bytes, mtime_ns, title, duration_s, "
        "bitrate, video_codec, width, height, resolution, fps, status, est_size_bytes) "
        "VALUES (?, ?, 'Movie (2020).mkv', ?, ?, 'Movie', ?, 20000000, 'h264', 1920, 1080, '1080p', 24, "
        "'eligible', 5000)",
        (lib_id, str(src), st.st_size, st.st_mtime_ns, duration_s),
    ).lastrowid

    pool = WorkerPool(db, data_dir)
    pool.hb = handbrake.HandBrakeInfo(path="HandBrakeCLI", version="1.11.2", encoders=["x265_10bit"])

    info = MediaInfo(
        width=1920, height=1080, fps=24.0, duration_s=duration_s, video_codec="h264",
        audio=[AudioTrack("ac3", None, 6, "eng", True)],
    )
    monkeypatch.setattr("mediaopt.worker.probe", lambda p, *_a, **_k: (
        (MediaInfo(duration_s=10.0), {}) if "job-" in str(p) and "-sample" in str(p) else (info, {})
    ))
    monkeypatch.setattr(dynamic_hdr, "plan", lambda *_a, **_k: SimpleNamespace(
        found=dynamic_hdr.Dynamic(), how=None, reason=None, expected=None))
    monkeypatch.setattr(subtracks, "add_to_video", lambda *_a, **_k: None)
    monkeypatch.setattr(verify, "verify_output", lambda *_a, **_k: verify.VerifyResult(ok=True, checks=[], warnings=[]))
    return db, pool, lib_id, mid, src


def test_worker_sample_skips_already_compressed_cleanly_and_retry_bypasses(tmp_path, monkeypatch):
    src_size = 100_000
    db, pool, lib_id, mid, src = _setup_worker(tmp_path, monkeypatch, duration_s=3600.0, src_bytes=b"a" * src_size)
    scan = scanner.Scanner(db)
    encode_calls = []
    sample_calls = []

    def fake_sample(jid, cmd, timeout=180):
        sample_calls.append(cmd)
        out = Path(cmd[cmd.index("-o") + 1])
        # ~124% of source size: 10s * 344 bytes/s -> 124_000 bytes over 3600s (~34.4 B/s -> 344 B per 10s)
        out.write_bytes(b"s" * 344)

    def fake_encode(jid, cmd, log):
        encode_calls.append(cmd)
        Path(cmd[cmd.index("-o") + 1]).write_bytes(b"e" * 80_000)

    monkeypatch.setattr(pool, "_run_sample_clip", fake_sample)
    monkeypatch.setattr(pool, "_encode", fake_encode)

    enq = jobs.enqueue(db, [mid])
    job = jobs.claim_next(db, "cpu", lambda j: True)
    pool.run_job(job)

    assert len(sample_calls) == 2
    assert encode_calls == []
    done = db.one("SELECT * FROM jobs WHERE id=?", (enq["added"][0],))
    assert done["status"] == "skipped"
    assert done["progress"] == 100
    assert "Already compressed" in done["message"]
    assert "larger" in done["message"]
    assert db.one("SELECT COUNT(*) n FROM jobs WHERE status='failed'")["n"] == 0

    media = db.one("SELECT * FROM media_files WHERE id=?", (mid,))
    assert media["status"] == "skipped"
    assert media["est_size_bytes"] == pytest.approx(123_840, rel=0.01)

    # batch.explain returns already_compressed, batch.plan excludes it for same profile
    rows = [{"id": mid, "status": media["status"]}]
    batch.explain(db, rows)
    assert rows[0]["reason"]["kind"] == "already_compressed"
    assert "Already compressed" in rows[0]["reason"]["text"]
    assert batch.plan(db, library_id=lib_id)["items"] == []

    # Rescan preserves skipped status and predicted size
    lib = db.one("SELECT * FROM libraries WHERE id=?", (lib_id,))
    scan._apply_rules(mid, lib, profiles.get(lib["profile"], db))
    media_after = db.one("SELECT * FROM media_files WHERE id=?", (mid,))
    assert media_after["status"] == "skipped"
    assert media_after["est_size_bytes"] == media["est_size_bytes"]

    # Retry ("Convert anyway") sets skip_sample=1 and runs full conversion without sampling
    jobs.retry(db, done["id"])
    retry_job = jobs.claim_next(db, "cpu", lambda j: True)
    assert retry_job["skip_sample"] == 1
    sample_calls.clear()
    pool.run_job(retry_job)
    assert sample_calls == []
    assert len(encode_calls) == 1
    assert db.one("SELECT status FROM jobs WHERE id=?", (retry_job["id"],))["status"] == "completed"


def test_worker_sample_proceeds_when_savings_good(tmp_path, monkeypatch):
    src_size = 100_000
    db, pool, _, mid, _ = _setup_worker(tmp_path, monkeypatch, duration_s=3600.0, src_bytes=b"a" * src_size)
    encode_calls = []

    def fake_sample(jid, cmd, timeout=180):
        # 60% of source size -> 40% savings -> should convert
        Path(cmd[cmd.index("-o") + 1]).write_bytes(b"s" * 167)

    def fake_encode(jid, cmd, log):
        encode_calls.append(cmd)
        Path(cmd[cmd.index("-o") + 1]).write_bytes(b"e" * 60_000)

    monkeypatch.setattr(pool, "_run_sample_clip", fake_sample)
    monkeypatch.setattr(pool, "_encode", fake_encode)

    jobs.enqueue(db, [mid])
    job = jobs.claim_next(db, "cpu", lambda j: True)
    pool.run_job(job)
    assert len(encode_calls) == 1
    done = db.one("SELECT * FROM jobs WHERE id=?", (job["id"],))
    assert done["status"] == "completed"


def test_worker_sample_error_falls_through_to_full_encode(tmp_path, monkeypatch):
    db, pool, _, mid, _ = _setup_worker(tmp_path, monkeypatch, duration_s=3600.0, src_bytes=b"a" * 100_000)
    encode_calls = []

    def broken_sample(jid, cmd, timeout=180):
        raise RuntimeError("boom during sample")

    def fake_encode(jid, cmd, log):
        encode_calls.append(cmd)
        Path(cmd[cmd.index("-o") + 1]).write_bytes(b"e" * 60_000)

    monkeypatch.setattr(pool, "_run_sample_clip", broken_sample)
    monkeypatch.setattr(pool, "_encode", fake_encode)

    jobs.enqueue(db, [mid])
    job = jobs.claim_next(db, "cpu", lambda j: True)
    pool.run_job(job)
    assert len(encode_calls) == 1
    done = db.one("SELECT * FROM jobs WHERE id=?", (job["id"],))
    assert done["status"] == "completed"
    assert "Sample check could not finish" in done["log"]


def test_worker_skips_sample_when_disabled_or_short(tmp_path, monkeypatch):
    def fail_sample(*_a, **_k):
        raise AssertionError("should not sample")

    def fake_enc(jid, cmd, log):
        Path(cmd[cmd.index("-o") + 1]).write_bytes(b"e" * 5_000)

    # Case 1: sample_check == "off"
    db, pool, _, mid, _ = _setup_worker(tmp_path / "off", monkeypatch, duration_s=3600.0)
    db.execute("INSERT INTO settings(key, value) VALUES ('sample_check', ?)", (json.dumps("off"),))
    monkeypatch.setattr(pool, "_sample_size_check", fail_sample)
    monkeypatch.setattr(pool, "_encode", fake_enc)
    jobs.enqueue(db, [mid])
    job = jobs.claim_next(db, "cpu", lambda j: True)
    pool.run_job(job)
    assert db.one("SELECT status FROM jobs WHERE id=?", (job["id"],))["status"] == "completed"

    # Case 2: duration < SAMPLE_MIN_DURATION_S
    db2, pool2, _, mid2, _ = _setup_worker(tmp_path / "short", monkeypatch, duration_s=120.0)
    monkeypatch.setattr(pool2, "_sample_size_check", fail_sample)
    monkeypatch.setattr(pool2, "_encode", fake_enc)
    jobs.enqueue(db2, [mid2])
    job2 = jobs.claim_next(db2, "cpu", lambda j: True)
    pool2.run_job(job2)
    assert db2.one("SELECT status FROM jobs WHERE id=?", (job2["id"],))["status"] == "completed"


def test_sample_positions_and_average_fps():
    # 2x30s clips at 25% and 70% into a 1-hour video (centered on each mark)
    assert handbrake.sample_positions(3600.0) == [885, 2505]
    assert handbrake.parse_average_fps("average encoding speed for job is 142.5 fps") == 142.5
    assert handbrake.parse_average_fps("average encoding speed for job is 0.0 fps") is None
    assert handbrake.parse_average_fps("no speed here") is None


def test_sample_check_setting_validation(app_env):
    _, client = app_env
    for mode in ("auto", "scan", "before_convert", "off"):
        assert client.put("/api/settings/sample_check", json={"value": mode}).status_code == 200
        assert client.get("/api/settings").json()["sample_check"] == mode
    assert client.put("/api/settings/sample_check", json={"value": "bogus"}).status_code == 400


def test_library_sampler_caches_size_speed_and_skips_already_compressed(tmp_path, monkeypatch):
    src_size = 100_000
    db, pool, lib_id, mid, _ = _setup_worker(tmp_path, monkeypatch, duration_s=3600.0, src_bytes=b"a" * src_size)
    db.execute("INSERT INTO settings(key, value) VALUES ('verified_hw_encoders', ?)",
               (json.dumps(["nvenc_h265_10bit"]),))
    pool.hb = handbrake.HandBrakeInfo(path="HandBrakeCLI", version="1.11.2",
                                      encoders=["x265_10bit", "nvenc_h265_10bit"])

    smp = sampler.LibrarySampler(db, pool)
    def fake_probe(p, *_a, **_k):
        if "sample-" in str(p):
            return MediaInfo(duration_s=10.0), {}
        return MediaInfo(width=1920, height=1080, fps=24.0, duration_s=3600.0, video_codec="h264",
                         audio=[AudioTrack("ac3", None, 6, "eng", True)]), {}

    monkeypatch.setattr("mediaopt.sampler.probe", fake_probe)
    monkeypatch.setattr(dynamic_hdr, "plan", lambda *_a, **_k: SimpleNamespace(
        found=dynamic_hdr.Dynamic(), how=None, reason=None, expected=None))

    def fake_clip(cmd, respect_yield=True):
        # 2×10s clips predicting ~124% of source size
        Path(cmd[cmd.index("-o") + 1]).write_bytes(b"s" * 344)
        return "average encoding speed for job is 120.0 fps"

    monkeypatch.setattr(smp, "_run_clip", fake_clip)

    # Hardware-aware "auto": GPU library samples all files in background
    cand = smp._next_candidate()
    assert cand is not None and cand[0]["id"] == mid
    res = smp.sample_one(mid)
    assert res is not None and res["fps"] == 120.0

    m = db.one("SELECT * FROM media_files WHERE id=?", (mid,))
    assert m["sample_profile"] == "maximum_quality"
    assert m["sample_size_bytes"] == pytest.approx(123_840, rel=0.01)
    assert m["sample_fps"] == 120.0
    assert m["est_size_bytes"] == m["sample_size_bytes"]
    assert m["status"] == "skipped"

    rows = [{"id": mid, "status": m["status"]}]
    batch.explain(db, rows)
    assert rows[0]["reason"]["kind"] == "already_compressed"
    assert "Sample" in rows[0]["reason"]["text"] or "sample" in rows[0]["reason"]["text"]
    plan = batch.plan(db, library_id=lib_id)
    assert plan["items"] == [] and plan["left_out"]["already_compressed"] == 1

    # Yields when a conversion job is active or pool is paused/held
    pool.paused.set()
    assert smp._should_yield() is True
    pool.paused.clear()
    pool.held = "watching"
    assert smp._should_yield() is True
    pool.held = None
    assert smp._should_yield() is False
    jobs.enqueue(db, [mid])
    jobs.claim_next(db, "gpu", lambda j: True)
    assert smp._should_yield() is True


def test_library_sampler_cpu_policy_and_gpu_no_resample_on_convert(tmp_path, monkeypatch):
    # GPU library in "auto": worker.run_job does NOT re-sample during conversion
    db, pool, lib_id, mid, _ = _setup_worker(tmp_path / "gpu", monkeypatch, duration_s=3600.0, src_bytes=b"a" * 100_000)
    db.execute("INSERT INTO settings(key, value) VALUES ('verified_hw_encoders', ?)",
               (json.dumps(["nvenc_h265_10bit"]),))
    pool.hb = handbrake.HandBrakeInfo(path="HandBrakeCLI", version="1.11.2",
                                      encoders=["x265_10bit", "nvenc_h265_10bit"])

    def fail_sample(*_a, **_k):
        raise AssertionError("GPU auto mode should not sample during convert")

    monkeypatch.setattr(pool, "_sample_size_check", fail_sample)
    monkeypatch.setattr(
        pool, "_encode", lambda jid, cmd, log: Path(cmd[cmd.index("-o") + 1]).write_bytes(b"e" * 50_000))
    jobs.enqueue(db, [mid])
    job = jobs.claim_next(db, "gpu", lambda j: True)
    pool.run_job(job)
    assert db.one("SELECT status FROM jobs WHERE id=?", (job["id"],))["status"] == "completed"

    # CPU-only library: "auto" skips bulk background sweep, "scan" enables it
    db2, pool2, lib2, mid2, _ = _setup_worker(
        tmp_path / "cpu", monkeypatch, duration_s=3600.0, src_bytes=b"a" * 100_000)
    smp2 = sampler.LibrarySampler(db2, pool2)
    assert smp2._next_candidate() is None
    assert smp2.status()["libraries"][0]["active_mode"] == "arrivals_only"
    db2.execute("INSERT INTO settings(key, value) VALUES ('sample_check', ?)", (json.dumps("scan"),))
    assert smp2._next_candidate() is not None
    assert smp2.status()["libraries"][0]["active_mode"] == "all"


def test_library_sampler_error_and_profile_change_invalidation(tmp_path, monkeypatch):
    db, pool, lib_id, mid, _ = _setup_worker(tmp_path, monkeypatch, duration_s=3600.0, src_bytes=b"a" * 100_000)
    db.execute("INSERT INTO settings(key, value) VALUES ('sample_check', ?)", (json.dumps("scan"),))
    smp = sampler.LibrarySampler(db, pool)
    def fake_probe(p, *_a, **_k):
        if "sample-" in str(p):
            return MediaInfo(duration_s=10.0), {}
        return MediaInfo(width=1920, height=1080, fps=24.0, duration_s=3600.0, video_codec="h264",
                         audio=[AudioTrack("ac3", None, 6, "eng", True)]), {}

    monkeypatch.setattr("mediaopt.sampler.probe", fake_probe)
    monkeypatch.setattr(dynamic_hdr, "plan", lambda *_a, **_k: SimpleNamespace(
        found=dynamic_hdr.Dynamic(), how=None, reason=None, expected=None))

    def broken_clip(*_a, **_k):
        raise RuntimeError("corrupt frame")

    monkeypatch.setattr(smp, "_run_clip", broken_clip)
    assert smp.sample_one(mid) is None
    m = db.one("SELECT * FROM media_files WHERE id=?", (mid,))
    assert m["sample_error"] and "corrupt frame" in m["sample_error"]
    assert m["status"] == "eligible"  # never marks file as failed
    assert smp._next_candidate() is None  # does not loop forever

    # Changing library profile invalidates cached sample and re-queues candidate
    db.execute("UPDATE libraries SET profile='balanced' WHERE id=?", (lib_id,))
    assert smp._next_candidate() is not None


def test_watcher_samples_new_arrival_before_auto_optimize(tmp_path, monkeypatch):
    db, pool, lib_id, mid, _ = _setup_worker(tmp_path, monkeypatch, duration_s=3600.0, src_bytes=b"a" * 100_000)
    db.execute("UPDATE libraries SET watch=1, auto_optimize=1 WHERE id=?", (lib_id,))
    smp = sampler.LibrarySampler(db, pool)
    def fake_probe(p, *_a, **_k):
        if "sample-" in str(p):
            return MediaInfo(duration_s=10.0), {}
        return MediaInfo(width=1920, height=1080, fps=24.0, duration_s=3600.0, video_codec="h264",
                         audio=[AudioTrack("ac3", None, 6, "eng", True)]), {}

    monkeypatch.setattr("mediaopt.sampler.probe", fake_probe)
    monkeypatch.setattr(dynamic_hdr, "plan", lambda *_a, **_k: SimpleNamespace(
        found=dynamic_hdr.Dynamic(), how=None, reason=None, expected=None))
    monkeypatch.setattr(smp, "_run_clip", lambda cmd, respect_yield=True: (
        Path(cmd[cmd.index("-o") + 1]).write_bytes(b"s" * 344), "average encoding speed for job is 90.0 fps")[1])

    scan = scanner.Scanner(db)
    w = watcher.Watcher(db, scan, sampler=smp)
    lib = db.one("SELECT * FROM libraries WHERE id=?", (lib_id,))
    media = db.one("SELECT * FROM media_files WHERE id=?", (mid,))
    w._arrived(lib, media)

    # Already-compressed arrival must NOT be auto-queued!
    assert db.one("SELECT COUNT(*) n FROM jobs")["n"] == 0
    assert db.one("SELECT status FROM media_files WHERE id=?", (mid,))["status"] == "skipped"


def test_sampler_yields_during_hw_test_and_parses_live_stdout_fps(tmp_path, monkeypatch):
    db, pool, _, mid, _ = _setup_worker(tmp_path, monkeypatch, duration_s=3600.0, src_bytes=b"a" * 100_000)
    db.execute("INSERT INTO settings(key, value) VALUES ('sample_check', ?)", (json.dumps("scan"),))
    busy = [True]
    smp = sampler.LibrarySampler(db, pool, is_busy=lambda: busy[0])
    assert smp._should_yield() is True
    busy[0] = False
    assert smp._should_yield() is False

    def fake_probe(p, *_a, **_k):
        if "sample-" in str(p):
            return MediaInfo(duration_s=10.0), {}
        return MediaInfo(width=1920, height=1080, fps=24.0, duration_s=3600.0, video_codec="h264",
                         audio=[AudioTrack("ac3", None, 6, "eng", True)]), {}

    monkeypatch.setattr("mediaopt.sampler.probe", fake_probe)
    monkeypatch.setattr(dynamic_hdr, "plan", lambda *_a, **_k: SimpleNamespace(
        found=dynamic_hdr.Dynamic(), how=None, reason=None, expected=None))

    def fake_clip(cmd, respect_yield=True):
        Path(cmd[cmd.index("-o") + 1]).write_bytes(b"s" * 167)
        stdout = "Encoding: task 1 of 1, 80.00 % (155.00 fps, avg 148.50 fps, ETA 00h00m01s)\r\n"
        stderr = "average encoding speed for job is 0.0 fps\n"
        return stdout, stderr

    monkeypatch.setattr(smp, "_run_clip", fake_clip)
    res = smp.sample_one(mid)
    assert res is not None and res["fps"] == 148.5


def test_system_status_hides_hw_test_prompt_while_running(app_env):
    app, client = app_env
    st = client.get("/api/system/status").json()
    assert "hw_test_running" in st
    assert st["hw_test_running"] is False


def test_sampler_api_endpoints(app_env):
    app, client = app_env
    st = client.get("/api/sampler/status")
    assert st.status_code == 200
    assert "mode" in st.json() and "libraries" in st.json()
    assert client.post("/api/sampler/pause?paused=true").json() == {"paused": True}
    assert client.post("/api/sampler/pause?paused=false").json() == {"paused": False}
    assert client.post("/api/libraries/999/resample").status_code == 404


@needs_engines
def test_real_handbrake_library_sampler_end_to_end(app_env, library, monkeypatch):
    app, client = app_env
    r = client.post("/api/libraries", json={
        "name": "Movies", "kind": "movies", "root_path": str(library / "Movies"),
        "profile": "balanced",
    })
    assert r.status_code == 201
    lib_id = r.json()["id"]
    app.state.scanner.scan(lib_id)
    movie = next(m for m in client.get("/api/media", params={"library_id": lib_id}).json()["items"]
                 if "Test Movie" in (m["title"] or ""))
    monkeypatch.setattr(handbrake, "SAMPLE_MIN_DURATION_S", 2)
    monkeypatch.setattr(handbrake, "SAMPLE_CLIP_SECONDS", 2)
    app.state.pool.hb = handbrake.detect()
    res = app.state.sampler.sample_one(movie["id"])
    assert res is not None and res["predicted_bytes"] > 0 and (res["fps"] or 0) > 0
    listed = next(m for m in client.get("/api/media", params={"library_id": lib_id}).json()["items"]
                  if m["id"] == movie["id"])
    assert listed["sampled"] is True
    assert listed["sample_fps"] > 0
    assert listed["sample_est_seconds"] is not None


@needs_engines
def test_real_handbrake_sample_command_produces_prediction(library, tmp_path):
    import subprocess

    src = next(p for p in (library / "Movies").rglob("*") if p.is_file() and "Test Movie" in p.name)
    info, _ = probe(str(src))
    hb = handbrake.detect()
    assert hb is not None
    out = tmp_path / "sample.mkv"
    cmd = handbrake.build_command(
        hb.path, str(src), str(out), profiles.get("balanced"), "x265_10bit", info=info, sample=(0, 2)
    )
    r = subprocess.run(cmd, capture_output=True, timeout=120)
    assert r.returncode == 0, r.stderr.decode(errors="replace")[-500:]
    assert out.exists() and out.stat().st_size > 0
    clip_info, _ = probe(str(out))
    pred = handbrake.predict_size_from_samples(
        [(out.stat().st_size, clip_info.duration_s or 2.0)], info.duration_s or 10.0)
    assert pred is not None and pred > 0
