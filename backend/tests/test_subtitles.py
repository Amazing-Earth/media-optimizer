"""Subtitle discovery, sync rules, and real ffsubsync runs on generated voice-like clips."""
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from mediaopt import db as dbmod
from mediaopt import subtitles
from mediaopt.db import Database
from mediaopt.engines import subsync
from mediaopt.engines.subsync import SyncResult

needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
                                  reason="ffmpeg not installed")


# ---- discovery --------------------------------------------------------------
def test_match_sidecars():
    names = ["Movie.mkv", "Movie.2.mkv", "Movie.srt", "Movie.en.srt", "Movie.eng.forced.srt", "Movie.pt-BR.ASS",
             "Movie.2.en.srt", "Movie 3.en.srt", "Movie.French.vtt", "Movie.en.txt", ".Movie.en.srt.mediaopt-staged"]
    assert subtitles.match_sidecars("Movie.mkv", names) == [
        ("Movie.French.vtt", "fra", False), ("Movie.en.srt", "eng", False), ("Movie.eng.forced.srt", "eng", True),
        ("Movie.pt-BR.ASS", "por", False), ("Movie.srt", None, False)]
    assert subtitles.match_sidecars("Movie.2.mkv", names) == [("Movie.2.en.srt", "eng", False)]


def test_choose_audio():
    tracks = [{"language": "rus", "default": True}, {"language": "eng", "title": "Director's Commentary"},
              {"language": "eng"}]
    assert subtitles.choose_audio(tracks, "eng") == 2
    assert subtitles.choose_audio(tracks, "fra") == 0
    assert subtitles.choose_audio(tracks[1:2], None) == 0  # commentary is better than nothing
    assert subtitles.choose_audio([], "eng") is None


def _media(db, root, probe):
    db.execute("INSERT INTO libraries(id, name, kind, root_path) VALUES (1,'M','movies',?)", (str(root),))
    db.execute("INSERT INTO media_files(id, library_id, path, rel_path, size_bytes, mtime_ns, probe_json) "
               "VALUES (1,1,?,'a.mkv',1,1,?)", (str(root / "a.mkv"), json.dumps(probe)))


def test_discover_records_updates_and_removes(tmp_path):
    db = Database(tmp_path / "t.db")
    _media(db, tmp_path, {"subtitles": [{"codec": "hdmv_pgs_subtitle", "language": "eng"},
                                        {"codec": "subrip", "language": "ger", "title": "Forced"}]})
    srt = tmp_path / "a.en.srt"
    srt.write_text("x")
    video = str(tmp_path / "a.mkv")
    subtitles.discover(db, 1, video, ["a.mkv", "a.en.srt"])
    rows = db.query("SELECT kind, codec, language, forced, is_text, status FROM subtitles ORDER BY kind, stream_index")
    assert [tuple(r.values()) for r in rows] == [
        ("embedded", "hdmv_pgs_subtitle", "eng", 0, 0, "image"), ("embedded", "subrip", "deu", 1, 1, "found"),
        ("sidecar", "subrip", "eng", 0, 1, "found")]

    db.execute("UPDATE subtitles SET status='in_sync' WHERE kind='sidecar'")
    subtitles.discover(db, 1, video, ["a.en.srt"])
    assert db.one("SELECT status FROM subtitles WHERE kind='sidecar'")["status"] == "in_sync"
    srt.write_text("edited")
    subtitles.discover(db, 1, video, ["a.en.srt"])
    assert db.one("SELECT status FROM subtitles WHERE kind='sidecar'")["status"] == "found"
    subtitles.discover(db, 1, video, [])
    assert db.one("SELECT COUNT(*) n FROM subtitles")["n"] == 2


def test_migration_keeps_existing_data(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    with monkeypatch.context() as m:
        m.setattr(dbmod, "MIGRATIONS", dbmod.MIGRATIONS[:1])
        old = Database(path)
        old.execute("INSERT INTO settings(key, value) VALUES ('k','1')")
        old.close()
    new = Database(path)
    assert new.one("SELECT value FROM settings WHERE key='k'")["value"] == "1"
    assert new.query("SELECT * FROM subtitles") == []
    with pytest.raises(sqlite3.IntegrityError):
        new.execute("INSERT INTO subtitles(media_id, kind, codec, is_text) VALUES (99,'sidecar','subrip',1)")


# ---- judging ----------------------------------------------------------------
def result(**kw):
    base = {"offset_s": -2.5, "scale": 1.0, "score": 1.0, "cues": 100, "max_shift_s": 2.5, "parts": [0.0, 0.1, -0.1]}
    return SyncResult(**{**base, **kw})


@pytest.mark.parametrize("change, verdict", [
    ({}, "shift"),
    ({"offset_s": 0.1, "max_shift_s": 0.1}, "in_sync"),
    ({"offset_s": 0.0, "scale": 1.043, "max_shift_s": 200.0}, "shift"),  # 25 fps subtitle on a 24 fps film
    ({"offset_s": 130.0}, "needs_review"),
    ({"scale": 1.2}, "needs_review"),
    ({"parts": [0.0, 0.0, 12.0]}, "needs_review"),  # different cut after the middle
    ({"parts": []}, "needs_review"),
    ({"cues": 4}, "needs_review"),
])
def test_judge(change, verdict):
    assert subsync.judge(result(**change))[0] == verdict


# ---- real runs --------------------------------------------------------------
def _scan(app_env, library, mode="auto_recovery"):
    app, client = app_env
    r = client.post("/api/libraries", json={"name": "Subs", "kind": "movies", "root_path": str(library / "Subtitles"),
                                            "protection_mode": mode})
    assert r.status_code == 201, r.text
    app.state.scanner.scan(r.json()["id"])
    return app, client, {m["title"]: m for m in client.get("/api/media").json()["items"]}


def _sync(app, client, media):
    assert client.post("/api/subtitles/sync", json={"media_ids": [media["id"]]}).json()["queued"] == 1
    assert app.state.subs.run_next() and not app.state.subs.run_next()
    rows = client.get(f"/api/media/{media['id']}/subtitles").json()
    assert len(rows) == 1
    return rows[0]


def _starts(path):
    return [e.start / 1000 for e in subsync.load_subs(path)]


def _snapshot(root: Path):
    return {p.relative_to(root): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


def _good_starts(library):
    return _starts(library / "Subtitles" / "Good Subs (2024)" / "Good Subs (2024).en.srt")


def _close(path, expected):
    return _starts(path) == pytest.approx(expected, abs=0.3)


@needs_ffmpeg
def test_late_sidecar_corrected_and_original_kept(app_env, library):
    app, client, media = _scan(app_env, library)
    srt = library / "Subtitles" / "Late Subs (2024)" / "Late Subs (2024).en.srt"
    before = srt.read_bytes()
    assert not _close(srt, _good_starts(library))
    s = _sync(app, client, media["Late Subs"])
    assert s["status"] == "synced", s["message"]
    assert s["offset_s"] == pytest.approx(-2.5, abs=0.3)
    assert _close(srt, _good_starts(library))
    recovered = list((library / "Subtitles" / ".mediaopt-recovery").rglob("*.srt"))
    assert [p.read_bytes() for p in recovered] == [before]
    # a rescan does not mistake our own change for a new file
    app.state.scanner.scan(media["Late Subs"]["library_id"])
    assert client.get(f"/api/media/{media['Late Subs']['id']}/subtitles").json()[0]["status"] == "synced"


@needs_ffmpeg
@pytest.mark.parametrize("title, status", [("Good Subs", "in_sync"), ("Wrong Subs", "needs_review")])
def test_good_left_alone_and_wrong_flagged(app_env, library, title, status):
    app, client, media = _scan(app_env, library)
    before = _snapshot(library)
    s = _sync(app, client, media[title])
    assert s["status"] == status, s["message"]
    assert _snapshot(library) == before


@needs_ffmpeg
def test_embedded_track_becomes_new_sidecar(app_env, library):
    app, client, media = _scan(app_env, library)
    before = _snapshot(library)
    s = _sync(app, client, media["Embedded Subs"])
    assert s["status"] == "synced", s["message"]
    new = library / "Subtitles" / "Embedded Subs (2024)" / "Embedded Subs (2024).en.srt"
    assert Path(s["output_path"]) == new and _close(new, _good_starts(library))
    after = _snapshot(library)
    assert after.pop(new.relative_to(library)) and after == before  # the MKV is byte-identical


@needs_ffmpeg
@pytest.mark.parametrize("title", ["Late Subs", "Embedded Subs"])
def test_dry_run_changes_nothing(app_env, library, title):
    app, client, media = _scan(app_env, library, "dry_run")
    before = _snapshot(library)
    s = _sync(app, client, media[title])
    assert s["status"] == "reported" and s["offset_s"] == pytest.approx(-2.5, abs=0.3)
    assert _snapshot(library) == before


@needs_ffmpeg
def test_manual_approval_and_reject(app_env, library):
    app, client, media = _scan(app_env, library, "manual_approval")
    before = _snapshot(library)
    s = _sync(app, client, media["Late Subs"])
    assert s["status"] == "review_required" and _snapshot(library) == before
    assert len(s["preview"]) == 5
    assert s["preview"][0]["old_s"] - s["preview"][0]["new_s"] == pytest.approx(2.5, abs=0.3)
    assert client.post(f"/api/subtitles/{s['id']}/reject").status_code == 200
    assert client.post(f"/api/subtitles/{s['id']}/approve").status_code == 409
    assert _snapshot(library) == before
    # a rejected subtitle is only checked again when forced
    ids = [media["Late Subs"]["id"]]
    assert client.post("/api/subtitles/sync", json={"media_ids": ids}).json() == {"queued": 0, "skipped": 1}
    assert client.post("/api/subtitles/sync", json={"media_ids": ids, "force": True}).json()["queued"] == 1
    app.state.subs.run_next()
    r = client.post(f"/api/subtitles/{s['id']}/approve")
    assert r.status_code == 200 and r.json()["status"] == "synced"
    assert _close(library / "Subtitles" / "Late Subs (2024)" / "Late Subs (2024).en.srt", _good_starts(library))


@needs_ffmpeg
def test_approval_refused_if_file_changed_meanwhile(app_env, library):
    app, client, media = _scan(app_env, library, "manual_approval")
    s = _sync(app, client, media["Late Subs"])
    srt = library / "Subtitles" / "Late Subs (2024)" / "Late Subs (2024).en.srt"
    srt.write_text("edited by hand", encoding="utf-8")
    assert client.post(f"/api/subtitles/{s['id']}/approve").status_code == 500
    assert srt.read_text(encoding="utf-8") == "edited by hand"


@needs_ffmpeg
def test_webvtt_and_styled_subtitles(app_env, library):
    folder = library / "Subtitles" / "Good Subs (2024)"
    good = subsync.load_subs(folder / "Good Subs (2024).en.srt")
    (folder / "Good Subs (2024).en.srt").unlink()
    good.shift(s=3)
    (folder / "Good Subs (2024).fr.vtt").write_text(good.to_string("vtt"), encoding="utf-8")
    (folder / "Good Subs (2024).en.ass").write_text(good.to_string("ass"), encoding="utf-8")
    app, client, media = _scan(app_env, library)
    m = media["Good Subs"]
    client.put("/api/settings/subtitle_languages", json={"value": ["eng", "fra"]})
    assert client.post("/api/subtitles/sync", json={"media_ids": [m["id"]]}).json()["queued"] == 2
    app.state.subs.run_next()
    good.shift(s=-3)
    expected = [e.start / 1000 for e in good]
    for s in client.get(f"/api/media/{m['id']}/subtitles").json():
        assert s["status"] == "synced", s["message"]
        assert _close(s["path"], expected)
    assert (folder / "Good Subs (2024).fr.vtt").read_text(encoding="utf-8").startswith("WEBVTT")
    assert "[V4+ Styles]" in (folder / "Good Subs (2024).en.ass").read_text(encoding="utf-8")


@needs_ffmpeg
def test_plex_badge_flag(app_env, library):
    app, client, media = _scan(app_env, library)
    assert not media["Good Subs"]["subs_need_transcode"]
    for codec, flagged in (("hdmv_pgs_subtitle", "picture"), ("ass", "styled"), ("subrip", None)):
        app.state.db.execute("UPDATE subtitles SET codec=? WHERE media_id=?", (codec, media["Good Subs"]["id"]))
        items = client.get("/api/media", params={"q": "Good Subs"}).json()["items"]
        assert items[0]["subs_need_transcode"] == flagged


def test_unknown_speech_detector_refused(app_env):
    _, client = app_env
    assert client.put("/api/settings/subtitle_vad", json={"value": "auditok"}).status_code == 200
    assert client.put("/api/settings/subtitle_vad", json={"value": "nope"}).status_code == 400
