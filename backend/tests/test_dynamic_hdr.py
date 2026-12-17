"""Dolby Vision and HDR10+ survive a conversion, or the app says why not."""
import json
import subprocess
import time
from pathlib import Path

import pytest
from conftest import HAVE_ENGINES
from test_e2e import _media, _run_next, _setup

from mediaopt import profiles, rules
from mediaopt.engines import dynamic_hdr, find_executable, handbrake, verify
from mediaopt.engines.dynamic_hdr import Dynamic, DynamicHdrError
from mediaopt.engines.ffprobe import MediaInfo, probe

needs_tools = pytest.mark.skipif(not HAVE_ENGINES or bool(dynamic_hdr.missing_tools()),
                                 reason="needs the engines, dovi_tool, hdr10plus_tool and mkvmerge")
BOTH = Dynamic(8, 1, True)
UHD = {"width": 3840, "height": 1608}


def _run(*cmd):
    subprocess.run([str(c) for c in cmd], check=True, capture_output=True)


def _source(hdr: str = "DV+HDR10", codec: str = "hevc") -> MediaInfo:
    return MediaInfo(video_codec=codec, hdr=hdr, color_transfer="smpte2084", **UHD)


# ---- what can be kept ---------------------------------------------------------
def test_names():
    assert str(BOTH) == "Dolby Vision (profile 8.1) and HDR10+"
    assert str(Dynamic(7, 6)) == "Dolby Vision (profile 7)"
    assert not Dynamic() and Dynamic(plus=True) and str(Dynamic(plus=True)) == "HDR10+"


def test_what_is_kept(monkeypatch):
    monkeypatch.setattr(dynamic_hdr, "missing_tools", lambda: [])

    def plan(encoder="nvenc_h265_10bit", profile="balanced", found=BOTH, source=None, **change):
        return dynamic_hdr.plan({**profiles.get(profile), **change}, encoder, source or _source(), found)
    assert plan().how == "inject" and plan().expected == BOTH
    assert plan("x265_10bit").how == plan("svt_av1_10bit").how == "encoder"
    assert plan("x265_10bit", "movies_1080p").how == "encoder"
    for p, why in ((plan("nvenc_av1_10bit"), "H.265"), (plan(profile="movies_1080p"), "smaller"),
                   (plan(container="av_mp4"), "MKV"), (plan(source=_source(codec="av1")), "original"),
                   (plan(keep_dynamic_hdr=False), "Settings"),
                   (plan("x265_10bit", keep_dynamic_hdr=False), "Settings")):
        assert p.how is None and why in p.reason and not p.expected
    assert plan(found=Dynamic()) == dynamic_hdr.Plan(Dynamic())
    # The second layer of a disc cannot be made again.
    assert plan(found=Dynamic(7, 6, True)).expected == BOTH


def test_dolby_vision_without_a_normal_picture_is_refused():
    for found, source in ((Dynamic(5, 0), _source()), (Dynamic(10, 0), MediaInfo(hdr="DV", color_transfer=None))):
        with pytest.raises(DynamicHdrError, match="wrong colours"):
            dynamic_hdr.plan(profiles.get("balanced"), "x265_10bit", source, found)


def test_missing_tools_stop_the_job_before_it_starts(monkeypatch):
    monkeypatch.setattr(dynamic_hdr, "find_executable", lambda name, *a: None if name == "dovi_tool" else name)
    with pytest.raises(DynamicHdrError, match="dovi_tool is missing"):
        dynamic_hdr.plan(profiles.get("balanced"), "nvenc_h265_10bit", _source(), BOTH)
    assert dynamic_hdr.plan(profiles.get("balanced"), "x265_10bit", _source(), BOTH).how == "encoder"


def test_rules_convert_dolby_vision_only_when_it_stays():
    media = {"size_bytes": 60 * 2**30, "duration_s": 7200, "fps": 24, "video_codec": "hevc", "audio_codecs": "ac3",
             "path": "a.mkv", "hdr": "DV+HDR10", **UHD}
    lib = {"min_size_bytes": 0, "min_savings_pct": 20}

    def kind(profile="balanced", hdr="DV+HDR10", **change):
        d = rules.evaluate({**media, "hdr": hdr}, lib, {**profiles.get(profile), **change})
        return "eligible" if d.eligible else d.kind
    assert kind() == "eligible"
    assert kind("balanced@av1") == kind("movies_1080p") == kind(hdr="DV") == "dolby_vision"
    assert kind("balanced@av1", keep_dynamic_hdr=False) == "eligible"


def test_setting(app_env):
    app, client = app_env
    db = app.state.db
    assert "keep_dynamic_hdr" not in profiles.get("balanced", db)
    assert client.put("/api/settings/keep_dynamic_hdr", json={"value": "no"}).status_code == 400
    assert client.put("/api/settings/keep_dynamic_hdr", json={"value": False}).status_code == 200
    assert profiles.get("balanced@av1", db)["keep_dynamic_hdr"] is False
    assert client.put("/api/settings/keep_dynamic_hdr", json={"value": True}).status_code == 200
    assert "keep_dynamic_hdr" not in profiles.get("balanced", db)


def test_handbrake_is_told_when_it_should_not_pass_them_on():
    def cmd(**kw):
        return handbrake.build_command("hb", "a", "b", profiles.get("balanced"), "x265_10bit", **kw)
    assert "--no-hdr-dynamic-metadata" not in cmd()
    assert "--no-hdr-dynamic-metadata" in cmd(dynamic_hdr=False)


def test_verify_notices_a_loss(monkeypatch):
    def check(plan, *got):
        left = list(got)
        monkeypatch.setattr(dynamic_hdr, "read", lambda *a: left.pop(0))
        res = verify.VerifyResult(ok=True)
        verify._check_dynamic(res, plan, "x", MediaInfo(duration_s=100), None)
        return res
    kept = dynamic_hdr.Plan(BOTH, "inject")
    assert check(kept, BOTH, BOTH).ok
    assert check(kept, Dynamic(10, 1, True), Dynamic(10, 1, True)).ok  # AV1
    assert not check(kept, BOTH, Dynamic(8, 1)).ok
    assert not check(kept, Dynamic(plus=True), BOTH).ok
    res = check(dynamic_hdr.Plan(BOTH, reason="because"))
    assert res.ok and "not in the new file: because" in res.warnings[0]


# ---- with the real programs ---------------------------------------------------
def _scene(n: int) -> dict:
    return {"BezierCurveData": {"Anchors": [102, 205, 307, 410, 512, 614, 717, 819, 922], "KneePointX": 0,
                                "KneePointY": 0},
            "LuminanceParameters": {"AverageRGB": 70 + n, "LuminanceDistributions": {
                "DistributionIndex": [1, 5, 10, 25, 50, 75, 90, 95, 99],
                "DistributionValues": [0, 2443, 98, 2, 10, 32, 72, 121, 2514]}, "MaxScl": [3194, 2608, 3284]},
            "NumberOfWindows": 1, "TargetedSystemDisplayMaximumLuminance": 500,
            "SceneFrameIndex": n, "SceneId": 0, "SequenceFrameIndex": n}


@pytest.fixture
def dolby(app_env, library, tmp_path):
    """The HDR sample of the library, given Dolby Vision and HDR10+. Returns (app, client, media, its path)."""
    app, client, lib_id = _setup(app_env, library, min_savings_pct=0)
    path = Path(_media(client, "HDR Sample")["path"])
    w = tmp_path / "make"
    w.mkdir()
    _run(find_executable("ffmpeg"), "-v", "error", "-i", path, "-map", "0:v:0", "-c", "copy", "-bsf:v",
         "hevc_mp4toannexb", "-f", "hevc", w / "a.hevc")
    count = len(dynamic_hdr._video_times(path, find_executable("ffprobe"), None))
    (w / "rpu.json").write_text(json.dumps({"cm_version": "V29", "profile": "8.1", "length": count, "level6": {
        "max_display_mastering_luminance": 1000, "min_display_mastering_luminance": 1,
        "max_content_light_level": 1000, "max_frame_average_light_level": 400}}))
    (w / "plus.json").write_text(json.dumps({
        "JSONInfo": {"HDR10plusProfile": "B", "Version": "1.0"}, "SceneInfo": [_scene(n) for n in range(count)],
        "SceneInfoSummary": {"SceneFirstFrameIndex": [0], "SceneFrameNumbers": [count]},
        "ToolInfo": {"Tool": "test", "Version": "1"}}))
    dovi, plus = find_executable("dovi_tool"), find_executable("hdr10plus_tool")
    _run(dovi, "generate", "-j", w / "rpu.json", "-o", w / "rpu.bin")
    _run(plus, "inject", "-i", w / "a.hevc", "-j", w / "plus.json", "-o", w / "b.hevc")
    _run(dovi, "inject-rpu", "-i", w / "b.hevc", "--rpu-in", w / "rpu.bin", "-o", w / "c.hevc")
    _run(find_executable("mkvmerge"), "-q", "-o", w / "new.mkv", "--default-duration", "0:24p", w / "c.hevc",
         "-D", path)
    (w / "new.mkv").replace(path)
    app.state.scanner.scan(lib_id)
    return app, client, _media(client, "HDR Sample"), str(path)


@needs_tools
def test_the_convert_page_says_what_stays(dolby):
    _, client, m, _ = dolby
    assert m["hdr"] == "DV+HDR10"

    def ask(**kw):
        return client.post("/api/queue/preview", json={"media_ids": [m["id"]], **kw}).json()["dynamic_hdr"]
    assert ask() == {"kept": 1, "lost": [], "name": str(BOTH), "checked": True}
    # Also named when the chosen format cannot keep any HDR, so that the page can say what would be lost.
    assert ask(codec="h264") == {"kept": 0, "lost": [], "name": str(BOTH), "checked": True}
    client.put("/api/settings/keep_dynamic_hdr", json={"value": False})
    assert ask()["lost"] == [{"reason": "keeping it is switched off in Settings", "count": 1}]


@needs_tools
def test_processor_keeps_both(dolby):
    app, client, m, path = dolby
    assert dynamic_hdr.read(path) == BOTH
    client.post("/api/queue", json={"media_ids": [m["id"]], "hardware": "cpu"})
    job = _run_next(app)
    assert job["status"] == "review_required", job["message"]
    assert f"\nHDR: {BOTH} kept" in job["message"]
    assert dynamic_hdr.read(job["output_path"]) == BOTH


@needs_tools
def test_both_are_put_back(dolby, monkeypatch):
    """As with a graphics card: HandBrake leaves them out and the app adds them."""
    app, client, m, path = dolby
    plan = dynamic_hdr.plan
    monkeypatch.setattr(dynamic_hdr, "plan", lambda *a: dynamic_hdr.Plan(plan(*a).found, "inject"))
    seen, put = [], dynamic_hdr.inject

    def inject(video, *a, **k):
        seen.append((dynamic_hdr.read(str(video)), probe(str(video))[0]))
        return put(video, *a, **k)
    monkeypatch.setattr(dynamic_hdr, "inject", inject)
    client.post("/api/queue", json={"media_ids": [m["id"]], "hardware": "cpu"})
    job = _run_next(app)
    assert job["status"] == "review_required", job["message"]
    without, before = seen[0]
    assert not without
    out = job["output_path"]
    assert dynamic_hdr.read(out) == BOTH
    after = probe(out)[0]
    assert (after.fps, len(after.audio), after.chapter_count) == (before.fps, len(before.audio), before.chapter_count)
    assert not list(app.state.pool.work_dir.glob("job-*"))
    for tool, cmd in (("dovi_tool", "extract-rpu"), ("hdr10plus_tool", "extract")):
        files = []
        for n, f in enumerate((path, out)):
            files.append(Path(app.state.pool.work_dir) / f"{tool}-{n}")
            _run(find_executable(tool), cmd, f, "-o", files[-1])
        assert files[0].read_bytes() == files[1].read_bytes()


def test_finding_skipped_frames():
    old = [n * 41.7083 for n in range(200)]

    def without(*gone, shift=0.0):
        return dynamic_hdr.skipped(old, [round(t + shift) for n, t in enumerate(old) if n not in gone])
    assert without() == []
    assert without(0, 1, 2) == [0, 1, 2] and without(7, 90, 91) == [7, 90, 91] and without(198, 199) == [198, 199]
    assert without(7, 90, shift=500) == [7, 90]  # the hole in the middle shows where it belongs
    assert without(0, 1, shift=500) is None  # the first two or the last two
    assert without(*range(100)) is None
    assert dynamic_hdr.skipped(old[:-1], old) is None
    assert dynamic_hdr.ranges([1, 2, 3, 7, 9, 10]) == [(1, 3), (7, 7), (9, 10)]


@needs_tools
def test_skipped_frames_are_left_out(dolby, tmp_path):
    """HandBrake skips what it cannot decode. The data of the other frames must not move."""
    _, _, _, path = dolby
    data = dynamic_hdr.Extraction(path, BOTH, tmp_path / "x")
    data.wait(lambda: None)
    times = data.times()
    assert times == pytest.approx(dynamic_hdr._video_times(Path(path), find_executable("ffprobe"), None), abs=1)
    video = tmp_path / "v.mkv"  # encoded again without its first three frames
    _run(find_executable("ffmpeg"), "-v", "error", "-i", path, "-map", "0:v:0", "-vf", "select='gte(n,3)'",
         "-fps_mode", "passthrough", "-c:v", "libx265", "-preset", "ultrafast", "-x265-params", "log-level=error",
         video)
    assert dynamic_hdr.inject(video, data, None, None) == len(times) - 3
    out = tmp_path / "out.json"
    _run(find_executable("hdr10plus_tool"), "extract", video, "-o", out)
    got = [s["LuminanceParameters"]["AverageRGB"] for s in json.loads(out.read_text())["SceneInfo"]]
    assert got == [70 + n for n in range(3, len(times))]


@needs_tools
def test_frames_that_do_not_match_leave_the_video_alone(dolby, tmp_path):
    _, _, _, path = dolby
    short = tmp_path / "short.mkv"
    _run(find_executable("ffmpeg"), "-v", "error", "-i", path, "-map", "0:v:0", "-vf", "setpts=N/(10*TB)",
         "-frames:v", "20", "-c:v", "libx265", "-preset", "ultrafast", "-x265-params", "log-level=error", short)
    was = short.read_bytes()
    data = dynamic_hdr.Extraction(path, BOTH, tmp_path / "x")
    data.wait(lambda: None)
    with pytest.raises(DynamicHdrError, match="frames"):
        dynamic_hdr.inject(short, data, None, None)
    assert short.read_bytes() == was


@needs_tools
def test_unreadable_original_and_stopping(dolby, tmp_path):
    _, _, _, path = dolby
    bad = tmp_path / "bad.mkv"
    bad.write_bytes(b"no video" * 100)
    data = dynamic_hdr.Extraction(str(bad), BOTH, tmp_path / "x")
    with pytest.raises(DynamicHdrError, match="could not be read"):
        data.wait(lambda: None)
    data = dynamic_hdr.Extraction(path, BOTH, tmp_path / "y")
    started = time.monotonic()
    data.stop()
    assert not data._thread.is_alive() and time.monotonic() - started < 20
    assert all(p.poll() is not None for p in data._procs)
