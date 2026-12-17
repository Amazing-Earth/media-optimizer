"""Settings made for one conversion on the Convert screen."""
import json

import pytest
from conftest import HAVE_ENGINES
from test_e2e import _media, _run_next, _setup

from mediaopt import jobs, profiles, rules
from mediaopt.engines import handbrake
from mediaopt.engines.ffprobe import probe

needs_engines = pytest.mark.skipif(not HAVE_ENGINES, reason="engines not installed")
BASE = {"name": "", "codec": "hevc", "encoder": "cpu", "quality": 24, "encoder_preset": "veryfast"}


def _custom(**kw):
    return {**BASE, "name": "x", **kw}


def test_encoder_words():
    assert [profiles.quality_scale(e) for e in ("x265_10bit", "svt_av1", "nvenc_h265", "qsv_av1", "vce_h264")] \
        == ["RF", "RF", "CQ", "ICQ", "QP"]
    nvenc = [handbrake._preset_for("nvenc_h265", p) for p in
             ("slowest", "slower", "slow", "medium", "fast", "faster", "veryfast")]
    assert nvenc == ["slowest", "slower", "slow", "medium", "fast", "faster", "fastest"]  # p7 to p1
    assert handbrake._preset_for("x265", "slowest") == "veryslow" and handbrake._preset_for("svt_av1", "slowest") == "2"


def test_size_limit():
    found = [handbrake.size_limit({"max_height": h}) for h in (1080, 720, 480)]
    assert found == [(1920, 1080), (1280, 720), (854, 480)]
    assert handbrake.size_limit({"max_width": 1000}) == (1000, None) and handbrake.size_limit({}) == (None, None)
    cmd = handbrake.build_command("hb", "i", "o", profiles.get("movies_1080p"), "x265_10bit")
    assert cmd[cmd.index("--maxWidth") + 1] == "1920" and "--loose-anamorphic" in cmd
    assert "--loose-anamorphic" not in handbrake.build_command("hb", "i", "o", profiles.get("balanced"), "x265")


def test_estimate_follows_the_width():
    m = {"duration_s": 7200, "size_bytes": 60 * 10**9, "width": 3840, "height": 1600, "fps": 24, "video_codec": "hevc",
         "audio_codecs": "ac3"}
    p = profiles.get("balanced")
    full, hd = rules.estimate_size(m, p), rules.estimate_size(m, {**p, "max_width": 1920, "max_height": 1080})
    assert hd < full / 3
    assert rules.estimate_size(m, {**p, "max_width": 7680}) == full  # never larger


@needs_engines
def test_preview_and_convert(app_env, library):
    app, client, _ = _setup(app_env, library, hardware="gpu", min_savings_pct=0)
    app.state.db.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('verified_hw_encoders', ?)",
                         (json.dumps(["nvenc_h265_10bit"]),))
    m = _media(client, "Test Movie")
    body = {"media_ids": [m["id"]], "convert_again": True}

    def preview(**kw):
        r = client.post("/api/queue/preview", json={**body, "custom": _custom(**kw)})
        assert r.status_code == 200, r.text
        return r.json()
    good = preview()
    lib = good["libraries"][0]
    # The choice made here goes before the graphics card of the library.
    assert (lib["uses"], lib["scale"], lib["quality"], lib["max_width"]) == ("cpu", "RF", 24, None)
    assert preview(quality=18)["est_size_bytes"] > good["est_size_bytes"] > preview(quality=32)["est_size_bytes"]
    card = preview(encoder="nvenc_h265_10bit", hw_quality=30)["libraries"][0]
    assert (card["uses"], card["scale"], card["quality"]) == ("gpu", "CQ", 30)
    assert not app.state.db.one("SELECT 1 FROM once_settings")  # looking stores nothing

    for bad in ({"encoder": "nvenc_h265", "bit_depth": 8, "hdr": "skip"},  # not tested here
                {"codec": "h264", "bit_depth": 10}, {"quality": 70}, {"max_width": 333}, {"max_width": 100000}):
        for url in ("/api/queue", "/api/queue/preview"):
            assert client.post(url, json={**body, "custom": _custom(**bad)}).status_code in (400, 422), bad

    width = (m["width"] // 2) & ~1
    choice = _custom(max_width=max(320, width), audio="convert_lossless", audio_encoder="av_aac")
    r = client.post("/api/queue", json={**body, "custom": choice}).json()
    assert len(r["added"]) == 1
    assert client.get("/api/queue").json()[0]["profile_name"] == "Custom (H.265, RF 24)"
    job = _run_next(app)
    assert job["status"] == "review_required", job["message"] + job["log"][-2000:]
    cmd = json.loads(job["command"])
    assert cmd[cmd.index("-q") + 1] == "24.0" and cmd[cmd.index("-e") + 1] == "x265_10bit"
    out = probe(job["output_path"])[0]
    assert out.width == choice["max_width"]
    assert abs(out.width / out.height - m["width"] / m["height"]) < 0.03  # both sides shrink
    # It is not a profile, cannot be edited, and the same choices are stored once.
    assert not any(p["key"].startswith("once") for p in client.get("/api/profiles").json())
    assert client.put(f"/api/profiles/{job['profile']}", json=_custom()).status_code == 404
    assert client.delete(f"/api/profiles/{job['profile']}").status_code == 404
    client.post(f"/api/jobs/{job['id']}/reject")
    client.post("/api/queue", json={**body, "custom": {**choice, "name": "other"}})
    again = jobs.list_jobs(app.state.db, ("queued",))
    assert again[0]["profile"] == job["profile"]


@needs_engines
def test_a_larger_limit_never_enlarges(app_env, library):
    app, client, _ = _setup(app_env, library, min_savings_pct=0)
    m = _media(client, "Test Movie")
    client.post("/api/queue", json={"media_ids": [m["id"]], "custom": _custom(max_width=3840, max_height=2160)})
    job = _run_next(app)
    out = probe(job["output_path"])[0]
    assert (out.width, out.height) == (m["width"], m["height"])


@needs_engines
def test_a_height_limit_shrinks_both_sides(app_env, library):
    app, client, _ = _setup(app_env, library, min_savings_pct=0)
    m = _media(client, "Test Movie")
    r = client.post("/api/queue", json={"media_ids": [m["id"]], "custom": _custom(max_height=480)}).json()
    assert r["added"]
    out = probe(_run_next(app)["output_path"])[0]
    assert out.height == 480 and abs(out.width / out.height - m["width"] / m["height"]) < 0.03


def test_hdr_rules_stay(app_env, tmp_path):
    app, client = app_env
    (tmp_path / "m").mkdir()
    lib = client.post("/api/libraries", json={"name": "a", "kind": "movies", "root_path": str(tmp_path / "m")}).json()
    mid = app.state.db.execute(
        "INSERT INTO media_files(library_id, path, rel_path, title, size_bytes, mtime_ns, hdr, width, height, "
        "duration_s, fps, video_codec, probe_json) VALUES (?,?,'f','F',9000000000,1,'HDR10',3840,2160,7200,24,'hevc',"
        "'{}')", (lib["id"], str(tmp_path / "m" / "f.mkv"))).lastrowid

    def blocked(**kw):
        r = client.post("/api/queue/preview", json={"media_ids": [mid], "custom": _custom(**kw)}).json()
        assert (r["total"], r["hdr"], r["uhd_hdr"]) == (1, 1, 1)
        return [b["reason"] for b in r["blocked"]]
    assert blocked() == []
    assert "HDR" in blocked(codec="h264", bit_depth=8, hdr="skip")[0]
    assert "HDR" in blocked(bit_depth=8, hdr="skip")[0]
    r = client.post("/api/queue/preview", json={"media_ids": [mid], "custom": _custom(bit_depth=8)})
    assert r.status_code == 422


def test_save_as_a_profile(app_env):
    _, client = app_env
    r = client.post("/api/profiles", json=_custom(name="Mine", max_width=1280, encoder_preset="slowest"))
    assert r.status_code == 201 and r.json()["max_width"] == 1280
