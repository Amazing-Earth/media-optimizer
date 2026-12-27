"""A sound track that does not play cleanly goes to Review with a choice, instead of failing the whole conversion."""
import json
import random
import subprocess
from pathlib import Path

import pytest
from conftest import HAVE_ENGINES
from test_e2e import _media, _run_next, _setup

from mediaopt import jobs, tracks
from mediaopt.engines import find_executable, verify
from mediaopt.engines.ffprobe import AudioTrack, probe
from mediaopt.engines.verify import problem_text, track_problems

engines = pytest.mark.skipif(not HAVE_ENGINES, reason="engines not installed")


def _ff(*args: str) -> None:
    subprocess.run([find_executable("ffmpeg"), "-v", "error", "-y", *args], check=True, capture_output=True)


def damaged_clip(folder: Path, name: str = "Damaged Sound (2020).mkv") -> Path:
    """20 seconds of picture, a 5.1 AC3 track with garbage in some frames after 6 s, and a clean AAC track."""
    folder.mkdir(parents=True, exist_ok=True)
    ac3 = folder / "a.ac3"
    _ff("-f", "lavfi", "-i", "sine=f=440:d=20", "-ac", "6", "-c:a", "ac3", "-b:a", "384k", str(ac3))
    data, rnd, size = bytearray(ac3.read_bytes()), random.Random(1), 1536  # bytes per frame at 384 kb/s
    for frame in range(200, 215):
        for k in range(40, size - 10, 3):
            data[frame * size + k] = rnd.randrange(256)
    ac3.write_bytes(data)
    out = folder / name
    _ff("-f", "lavfi", "-i", "testsrc2=s=320x240:d=20", "-f", "lavfi", "-i", "sine=f=300:d=20", "-i", str(ac3),
        "-map", "0", "-map", "2", "-map", "1", "-metadata:s:a:0", "language=ita", "-metadata:s:a:1", "language=eng",
        "-c:v", "libx264", "-preset", "ultrafast", "-c:a:0", "copy", "-c:a:1", "aac", str(out))
    ac3.unlink()
    return out


def test_leaving_out_sound_tracks():
    audio = [AudioTrack("ac3", None, 6, "ita", True), AudioTrack("flac", None, 8, "eng", False)]
    assert [c.index for c in tracks.choose_audio({"audio_leave_out": [0]}, audio)] == [1]
    assert tracks.is_selective({"audio_leave_out": [0]}) and not tracks.is_selective({"audio_leave_out": []})
    assert [c.index for c in tracks.choose_audio({"audio_leave_out": [0, 1]}, audio)] == [0, 1]  # never silent


def test_problem_text():
    p = {"track": 0, "language": "ita", "codec": "ac3", "channels": 6, "at": 252.4, "in_original": True}
    assert problem_text(p) == ("Sound track 1 (Italian, AC3 5.1) does not play cleanly from about 4:12. "
                               "The original has the same problem")
    assert problem_text({**p, "at": None, "in_original": None}) == \
        "Sound track 1 (Italian, AC3 5.1) does not play cleanly"


@engines
def test_damaged_sound_is_found_and_compared_with_the_original(tmp_path):
    clip = damaged_clip(tmp_path)
    out, _ = probe(str(clip))
    found = track_problems(str(clip), out, None, "full", None, None, None, str(clip), [0, 1])
    assert found and [p["track"] for p in found] == [0]
    assert found[0]["codec"] == "ac3" and found[0]["in_original"] is True and found[0]["language"] == "ita"
    assert 4 < found[0]["at"] < 9


@engines
def test_damaged_picture_still_fails(tmp_path):
    clip = damaged_clip(tmp_path)
    cut = tmp_path / "cut.mkv"
    raw = clip.read_bytes()
    cut.write_bytes(raw[:len(raw) // 3] + bytes(200_000) + raw[len(raw) // 3 + 200_000:])
    out, _ = probe(str(clip))
    assert track_problems(str(cut), out, None, "full", None, None, None, None, None) is None


@engines
def test_review_offers_converting_again_without_the_track(app_env, library, monkeypatch):
    damaged_clip(library / "Damaged")
    app, client, _ = _setup(app_env, library, sub="Damaged")
    real = verify.decode_check

    def check(path, *args, maps=None, **kwargs):
        """HandBrake repairs this clip's damage while copying; a real disc's can stay, as the test above shows."""
        if "work" in Path(path).parts and "job-" in Path(path).name and len(probe(path)[0].audio) == 2 \
                and maps in (None, ["-map", "0:a:0"]):
            kwargs.get("reached", {})["at"] = 6.5
            return False, "[ac3 @ 0] exponent 25 is out-of-range"
        if kwargs.get("window"):  # the original at that moment: as if it played cleanly, so this is a real problem
            return True, ""
        return real(path, *args, maps=maps, **kwargs)
    monkeypatch.setattr(verify, "decode_check", check)
    m = _media(client, "Damaged Sound")
    assert client.post("/api/queue", json={"media_ids": [m["id"]]}).status_code == 200
    j = _run_next(app)
    assert j["status"] == "review_required", j["message"]
    review = client.get("/api/queue", params={"status": "review_required"}).json()[0]
    assert [p["source_track"] for p in review["track_problems"]] == [0]
    assert "Sound track 1 (Italian, AC3 5.1)" in review["track_problems"][0]["text"]
    assert "Sound track 1" in review["message"]  # also on the warnings line

    assert client.post(f"/api/jobs/{j['id']}/again-without", json={"tracks": [0, 1]}).status_code == 409  # no sound
    r = client.post(f"/api/jobs/{j['id']}/again-without", json={})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/jobs/{j['id']}").json()["status"] == "rejected"
    again = _run_next(app)
    assert again["id"] == r.json()["job_id"] and again["status"] == "review_required", again["message"]
    row = app.state.db.one("SELECT audio_leave_out, track_problems, output_path FROM jobs WHERE id=?", (again["id"],))
    assert json.loads(row["audio_leave_out"]) == [0] and row["track_problems"] is None
    out, _ = probe(row["output_path"])
    assert [(a.codec, a.language) for a in out.audio] == [("aac", "eng")]
    assert jobs.list_jobs(app.state.db, ("review_required",))[0]["track_problems"] == []


def test_failed_check_on_the_graphics_card_offers_the_processor(app_env, library):
    app, client, _ = _setup(app_env, library)
    db, m = app.state.db, _media(client, "Test Movie")
    jid = client.post("/api/queue", json={"media_ids": [m["id"]]}).json()["added"][0]
    db.execute("UPDATE jobs SET status='failed', command=?, audio_leave_out='[1]', message=?, log=? WHERE id=?",
               (json.dumps(["HandBrakeCLI", "-e", "nvenc_h265_10bit"]),
                "Verification failed. Original kept. Dolby Vision (profile 8.6) -> Dolby Vision (profile 8.2)",
                "Verification: PASS output readable; FAIL Dolby Vision kept: 8.6 -> 8.2", jid))
    assert client.get("/api/jobs/gpu-failures").json() == []  # the processor would lose it the same way
    db.execute("UPDATE jobs SET message=?, log=? WHERE id=?",
               ("Verification failed. Original kept. broken picture",
                "Verification: PASS output readable; FAIL decodes without errors: broken picture", jid))
    assert [j["id"] for j in client.get("/api/jobs/gpu-failures").json()] == [jid]
    assert client.post(f"/api/jobs/{jid}/retry", params={"hardware": "gpu"}).status_code == 422
    assert client.post(f"/api/jobs/{jid}/retry", params={"hardware": "cpu"}).status_code == 200
    new = db.one("SELECT * FROM jobs WHERE id>? ", (jid,))
    assert new["hardware"] == "cpu" and new["skip_sample"] == 1 and new["audio_leave_out"] == "[1]"
    assert client.get("/api/jobs/gpu-failures").json() == []  # something newer was queued

    db.execute("DELETE FROM jobs WHERE id=?", (new["id"],))
    assert len(client.get("/api/jobs/gpu-failures").json()) == 1
    assert client.post(f"/api/jobs/{jid}/hide-gpu-failure").status_code == 200
    assert client.get("/api/jobs/gpu-failures").json() == []
    db.execute("UPDATE jobs SET command=? WHERE id=?", (json.dumps(["HandBrakeCLI", "-e", "x265_10bit"]), jid))
    assert jobs.gpu_failures(db, []) == []  # the processor already did it


def test_dolby_vision_8_6_labelled_8_1_still_counts_as_kept():
    """UHD Blu-ray discs label their HDR10 picture 6, and mkvmerge writes 1 when Dolby Vision is put back."""
    assert verify._same_base(1, 6) and verify._same_base(6, 1) and verify._same_base(2, 2)
    assert not verify._same_base(2, 1) and not verify._same_base(4, 1) and not verify._same_base(None, 1)
