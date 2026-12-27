"""Fixes from the 0.1.7.24 review: each case that went wrong before."""
import json
import time

from test_e2e import _media, _setup

from mediaopt import jobs, tracks
from mediaopt.engines.ffprobe import AudioTrack


def _review_job(app, client, title="Test Movie"):
    db, m = app.state.db, _media(client, title)
    jid = client.post("/api/queue", json={"media_ids": [m["id"]]}).json()["added"][0]
    out = app.state.settings.data_dir / f"job-{jid}.mkv"
    out.write_bytes(b"finished")
    db.execute("UPDATE jobs SET status='review_required', output_path=?, track_problems=? WHERE id=?",
               (str(out), json.dumps([{"source_track": 0}]), jid))
    db.execute("UPDATE media_files SET status='review_required', probe_json=? WHERE id=?",
               (json.dumps({"audio": [{}, {}]}), m["id"]))
    return db, m, jid, out


def test_convert_again_keeps_the_finished_file_when_it_cannot_queue(app_env, library):
    app, client, _ = _setup(app_env, library)
    db, m, jid, out = _review_job(app, client)
    db.execute("UPDATE media_files SET keep_as_is=1 WHERE id=?", (m["id"],))
    r = client.post(f"/api/jobs/{jid}/again-without", json={})
    assert r.status_code == 409 and "Don't convert" in r.text
    assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "review_required"
    assert out.exists()
    assert client.post(f"/api/jobs/{jid}/again-without", json={"tracks": [5]}).status_code == 409
    assert out.exists()


def test_leaving_out_the_last_wanted_track_keeps_it_out():
    audio = [AudioTrack("ac3", None, 6, "eng", True), AudioTrack("ac3", None, 6, "ita", False),
             AudioTrack("aac", None, 2, "fra", False)]
    prof = {"audio_languages": ["eng"], "audio_leave_out": [0]}
    assert [c.index for c in tracks.choose_audio(prof, audio)] == [1, 2]
    assert [c.index for c in tracks.choose_audio({**prof, "audio_leave_out": [0, 1, 2]}, audio)] == [0, 1, 2]


def test_gpu_failures_are_the_newest(app_env, library):
    app, client, _ = _setup(app_env, library)
    db, m = app.state.db, _media(client, "Test Movie")
    gpu = json.dumps(["HandBrakeCLI", "-e", "nvenc_h265_10bit"])
    with db.tx():
        for _ in range(230):
            db.execute("INSERT INTO jobs(media_id, profile, status, priority, position, hardware, command, message, "
                       "log) VALUES (?, 'storage_saver', 'failed', 0, 1, 'gpu', ?, 'Verification failed. x', "
                       "'FAIL decodes without errors')", (m["id"], gpu))
    newest = db.one("SELECT MAX(id) AS n FROM jobs")["n"]
    assert [j["id"] for j in jobs.gpu_failures(db, [])] == [newest]


def test_dont_convert_takes_a_waiting_job_out_of_the_queue(app_env, library):
    app, client, _ = _setup(app_env, library)
    db, m = app.state.db, _media(client, "Test Movie")
    jid = client.post("/api/queue", json={"media_ids": [m["id"]]}).json()["added"][0]
    r = client.post("/api/media/keep-as-is", json={"media_ids": [m["id"]]}).json()
    assert r["cancelled"] == 1
    assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "cancelled"
    assert db.one("SELECT status FROM media_files WHERE id=?", (m["id"],))["status"] != "queued"


def test_convert_window_uses_the_sampled_size(app_env, library):
    app, client, _ = _setup(app_env, library)
    db, m = app.state.db, _media(client, "Test Movie")
    db.execute("UPDATE media_files SET sample_profile='storage_saver', sample_size_bytes=? WHERE id=?",
               (m["size_bytes"] // 3, m["id"]))
    p = client.post("/api/queue/preview", json={"media_ids": [m["id"]]}).json()
    assert p["est_size_bytes"] + p["little_est_size_bytes"] == m["size_bytes"] // 3


def test_paused_time_does_not_count_in_step_times(app_env, library):
    app, client, _ = _setup(app_env, library)
    db, m = app.state.db, _media(client, "Test Movie")
    jid = client.post("/api/queue", json={"media_ids": [m["id"]]}).json()["added"][0]
    now = time.time()
    db.execute("UPDATE jobs SET status='converting', steps=? WHERE id=?",
               (json.dumps([["converting", now - 100, None]]), jid))
    jobs.pause_steps(db, True)
    steps = json.loads(db.one("SELECT steps FROM jobs WHERE id=?", (jid,))["steps"])
    steps[-1][1] -= 1000  # an hour-ish under Pause now
    steps[-2][2] = steps[-1][1]
    db.execute("UPDATE jobs SET steps=? WHERE id=?", (json.dumps(steps), jid))
    jobs.pause_steps(db, False)
    t = jobs.step_times(db.one("SELECT steps FROM jobs WHERE id=?", (jid,))["steps"])
    assert [s["name"] for s in t] == ["converting"] and t[0]["running"]
    assert t[0]["seconds"] < 150  # 100 s before the pause, none of the 1000 s under it
    jobs.pause_steps(db, True)
    jobs.begin_step(db, jid, "verifying")  # began under Pause now: its clock waits
    jobs.pause_steps(db, False)
    assert [s["name"] for s in jobs.step_times(db.one("SELECT steps FROM jobs WHERE id=?", (jid,))["steps"])] == \
        ["converting", "verifying"]


def test_a_new_library_is_scanned_straight_away(app_env, library):
    app, client = app_env
    app.state.scan_new_libraries = True
    r = client.post("/api/libraries", json={"name": "Movies", "kind": "movies", "root_path": str(library / "Movies"),
                                            "profile": "storage_saver", "watch": False})
    assert r.status_code == 201, r.text
    for _ in range(300):
        if app.state.db.one("SELECT COUNT(*) AS n FROM media_files")["n"] and \
                not app.state.scanner.states[r.json()["id"]].running:
            break
        time.sleep(0.1)
    assert app.state.db.one("SELECT COUNT(*) AS n FROM media_files")["n"] > 0


def test_approved_files_are_saved_one_at_a_time_in_order(app_env, library, monkeypatch):
    import threading
    app, client, _ = _setup(app_env, library)
    db, pool = app.state.db, app.state.pool
    app.state.save_in_background = True
    ids = []
    for title in ("Test Movie", "HDR Sample"):
        m = _media(client, title)
        jid = client.post("/api/queue", json={"media_ids": [m["id"]]}).json()["added"][0]
        db.execute("UPDATE jobs SET status='review_required', verified_sha256='x' WHERE id=?", (jid,))
        ids.append(jid)
    gate, order, running, most = threading.Event(), [], [0], [0]

    def save(jid, mode=None):
        running[0] += 1
        most[0] = max(most[0], running[0])
        gate.wait(5)
        order.append(jid)
        running[0] -= 1
    monkeypatch.setattr(pool, "finish_replacement", save)
    places = [client.post(f"/api/jobs/{j}/approve", params={"keep_original": True}).json() for j in ids]
    assert [p["place"] for p in places] == [1, 2] and all(p["queued"] for p in places)
    shown = {j["id"]: j["save_place"] for j in client.get("/api/queue", params={"status": "review_required"}).json()}
    assert shown == {ids[0]: 1, ids[1]: 2}
    gate.set()
    for _ in range(100):
        if len(order) == 2:
            break
        time.sleep(0.05)
    assert order == ids and most[0] == 1 and pool.waiting_saves() == []


def test_null_output_time_stamp_complaints_are_not_decoding_errors():
    """A variable frame rate remux gave these from ffmpeg's null output; the picture decoded fine."""
    from mediaopt.engines import verify
    dts = ("[null @ 0000024bfadc0900] Application provided invalid, non monotonically increasing dts to muxer in "
           "stream 0: 23991 >= 23991")
    assert verify.real_errors(f"{dts}\n{dts}\n") == ""
    bad = "[hevc @ 000001] Could not find ref with POC 12"
    assert verify.real_errors(f"{dts}\n{bad}") == bad


def test_sound_problems_at_the_very_end_or_copied_from_the_original_are_notes():
    from mediaopt.engines import verify
    end = {"track": 0, "source_track": 0, "language": "eng", "codec": "truehd", "channels": 8, "at": 7591.21,
           "in_original": True}
    same = {"track": 4, "source_track": 4, "language": "eng", "codec": "eac3", "channels": 6, "at": 180.1,
            "in_original": True}
    new = {**same, "track": 1, "source_track": 1, "in_original": False}
    real, notes = verify.sort_problems([end, same, new], 7591.23)
    assert real == [new] and notes == [same]
    assert verify.note_text(same) == ("Sound track 5 (English, EAC3 5.1) has a short glitch at about 3:00, "
                                      "the same as the original")


def test_review_says_which_track_is_the_only_one_in_its_language(app_env, library):
    app, client, _ = _setup(app_env, library)
    db, m = app.state.db, _media(client, "Test Movie")
    jid = client.post("/api/queue", json={"media_ids": [m["id"]]}).json()["added"][0]
    audio = [{"language": "rus"}, {"language": "rus"}, {"language": "eng"}]
    db.execute("UPDATE media_files SET probe_json=?, duration_s=3000 WHERE id=?", (json.dumps({"audio": audio}),
                                                                                    m["id"]))
    problems = [{"track": 2, "source_track": 2, "language": "eng", "at": 100, "in_original": False},
                {"track": 0, "source_track": 0, "language": "rus", "at": 2999.5, "in_original": False}]
    db.execute("UPDATE jobs SET status='review_required', track_problems=? WHERE id=?", (json.dumps(problems), jid))
    row = client.get("/api/queue", params={"status": "review_required"}).json()[0]
    assert [(p["track"], p["only_in_language"], p["language_name"]) for p in row["track_problems"]] == \
        [(2, True, "English")]  # the one at the very end is left out
