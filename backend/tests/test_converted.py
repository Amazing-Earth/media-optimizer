"""Files that were already converted are recognised, skipped and only converted again on request."""
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
from conftest import HAVE_ENGINES
from test_e2e import _media, _run_next, _setup

from mediaopt import converted, replace
from mediaopt import db as dbmod
from mediaopt.db import MIGRATIONS, Database
from mediaopt.engines.ffprobe import probe

needs_engines = pytest.mark.skipif(not HAVE_ENGINES, reason="engines not installed")


@pytest.mark.parametrize("name, stem", [
    ("Film (2020) - converted.mkv", "Film (2020)"), ("Film - Converted-2.mp4", "Film"), ("Film.optimized.mkv", "Film"),
    ("Film [small].mkv", "Film"), ("Film.mkv", None), ("The Converted (2021).mkv", None),
    ("Converted.mkv", None), (" - converted.mkv", None)])
def test_names(name, stem):
    assert converted.original_stem(name, " [small]") == stem


def test_tag_is_read():
    assert converted.read_tag({"MEDIAOPT_CONVERTED": "2026-12-15; Balanced"}) == ("2026-12-15", "Balanced")
    assert converted.read_tag({"comment": "mine | MEDIAOPT_CONVERTED=2026-12-15; My 4K"}) == ("2026-12-15", "My 4K")
    assert converted.read_tag({"comment": "converted"}) is None and converted.read_tag(None) is None


@pytest.mark.parametrize("value, ok", [(" - small", True), ("-x", True), ("", False), (" - ", False), ("a/b", False),
                                       ("a:b", False), ("abc.", False), ("abc ", False), (5, False), ("x" * 41, False)])
def test_ending_setting(app_env, value, ok):
    _, client = app_env
    r = client.put("/api/settings/converted_suffix", json={"value": value})
    assert r.status_code == (200 if ok else 400)


def test_separate_output_name(tmp_path):
    src = tmp_path / "Film (2020).mp4"
    src.write_bytes(b"original")
    for want in ("Film (2020) - converted.mkv", "Film (2020) - converted-1.mkv"):
        out = tmp_path / "job.mkv"
        out.write_bytes(b"new")
        assert Path(replace.place_separate_output(str(src), str(out))).name == want
    assert src.read_bytes() == b"original"


def test_old_database_is_filled_in(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "MIGRATIONS", MIGRATIONS[:7])
    db = Database(tmp_path / "x.db")
    db.execute("INSERT INTO libraries(name, kind, root_path) VALUES ('a','movies','x')")
    for i, message in enumerate(["replaced; 5 bytes saved", "dry run: verified", "saved alongside original as y"], 1):
        db.execute("INSERT INTO media_files(id, library_id, path, rel_path, size_bytes, mtime_ns, status) "
                   "VALUES (?,1,?,'a',1,1,'completed')", (i, str(i)))
        db.execute("INSERT INTO jobs(media_id, profile, status, position, message, finished_at) "
                   "VALUES (?,'balanced','completed',1,?,'2026-12-01 10:00:00')", (i, message))
    db.close()
    monkeypatch.undo()
    rows = Database(tmp_path / "x.db").query("SELECT converted_at, converted_with FROM media_files ORDER BY id")
    assert [r["converted_at"] for r in rows] == ["2026-12-01", None, "2026-12-01"]
    assert rows[0]["converted_with"] == "balanced"


@needs_engines
def test_converted_file_is_skipped_and_needs_a_yes(app_env, library):
    app, client, lib_id = _setup(app_env, library)
    m = _media(client, "Test Movie")
    client.post("/api/queue", json={"media_ids": [m["id"]], "profile": "storage_saver"})
    job = _run_next(app)
    final = client.post(f"/api/jobs/{job['id']}/approve").json()["final"]
    info, _ = probe(final)
    assert info.converted and info.converted[1] == "Storage Saver", job["log"][-2000:]
    assert (len(info.audio), len(info.subtitles), info.chapter_count) == (2, 1, 2)

    # A different profile for the library does not bring it back.
    client.patch(f"/api/libraries/{lib_id}", json={"profile": "maximum_quality", "min_savings_pct": 0})
    plan = client.get("/api/batch", params={"profile": "maximum_quality"}).json()
    assert m["id"] not in [x["id"] for x in plan["items"]] and plan["left_out"]["converted"] == 1
    r = client.post("/api/queue", json={"media_ids": [m["id"]]}).json()
    assert not r["added"] and r["converted"][0]["with"] == "Storage Saver" and r["converted"][0]["at"]
    r = client.post("/api/queue", json={"media_ids": [m["id"]], "convert_again": True}).json()
    assert len(r["added"]) == 1
    client.post(f"/api/jobs/{r['added'][0]}/cancel")
    assert client.get(f"/api/media/{m['id']}").json()["status"] == "skipped"

    # Moved to another name and scanned by a fresh installation: the tag inside the file is enough.
    folder = library / "Elsewhere"
    folder.mkdir()
    shutil.copyfile(final, folder / "Renamed (2001).mkv")
    new = client.post("/api/libraries", json={"name": "n", "kind": "movies", "root_path": str(folder)}).json()
    app.state.scanner.scan(new["id"])
    got = client.get("/api/media", params={"library_id": new["id"]}).json()["items"][0]
    assert got["status"] == "skipped" and got["converted"]["with"] == "Storage Saver"


@needs_engines
def test_both_files_kept(app_env, library):
    app, client, lib_id = _setup(app_env, library, protection_mode="separate_output")
    client.put("/api/settings/converted_suffix", json={"value": " - small"})
    m = _media(client, "Test Movie")
    client.post("/api/queue", json={"media_ids": [m["id"]]})
    job = _run_next(app)
    copy = Path(m["path"]).with_name(Path(m["path"]).stem + " - small.mkv")
    assert job["status"] == "completed" and copy.exists(), job["message"]
    # Even without any record, the copy marks its original.
    app.state.db.execute("DELETE FROM jobs")
    app.state.db.execute("DELETE FROM media_files")
    app.state.scanner.scan(lib_id)
    rows = {Path(x["path"]).name: x["converted"] for x in client.get("/api/media").json()["items"]}
    assert rows[Path(m["path"]).name]["sign"] == "copy" and rows[copy.name]["sign"] == "record"
    assert sum(x is None for x in rows.values()) == len(rows) - 2


@needs_engines
def test_mp4_is_marked(app_env, library):
    app, client, _ = _setup(app_env, library, sub="Movies", min_savings_pct=0)
    key = client.post("/api/profiles", json={"name": "Phone", "container": "av_mp4", "quality": 30}).json()["key"]
    m = _media(client, "Test Movie")
    client.post("/api/queue", json={"media_ids": [m["id"]], "profile": key})
    job = _run_next(app)
    assert job["status"] == "review_required", job["message"] + job["log"][-2000:]
    info, raw = probe(job["output_path"])
    assert info.converted[1] == "Phone" and info.chapter_count == 2 and len(info.subtitles) == 1
    tags = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_tag_string", "-of", "csv=p=0",
                           "-select_streams", "v", job["output_path"]], capture_output=True, text=True).stdout
    assert tags.strip() in ("hvc1", "hev1")


@needs_engines
def test_batch_plan(app_env, library):
    app, client, lib_id = _setup(app_env, library)
    plan = client.get("/api/batch").json()
    ids = [x["id"] for x in plan["items"]]
    assert ids and plan["needs_approval"] and plan["left_out"]["unreadable"] == 1  # the broken file
    assert all(x["est_size_bytes"] < x["size_bytes"] for x in plan["items"])
    assert client.get("/api/batch", params={"profile": "nope"}).status_code == 400
    assert client.get("/api/batch", params={"profile": "original"}).json()["items"] == []
    assert len(client.post("/api/queue", json={"media_ids": ids}).json()["added"]) == len(ids)
    plan = client.get("/api/batch").json()
    assert plan["items"] == [] and plan["left_out"]["working"] == len(ids)
    # A result that was turned down is not offered again with the same profile.
    db = app.state.db
    db.execute("UPDATE jobs SET status='rejected'")
    db.execute("UPDATE media_files SET status='eligible' WHERE status='queued'")
    assert client.get("/api/batch").json()["left_out"]["tried"] == len(ids)


@needs_engines
def test_full_disk_pauses_instead_of_failing(app_env, library, monkeypatch):
    app, client, _ = _setup(app_env, library)
    ids = [x["id"] for x in client.get("/api/batch").json()["items"]]
    client.post("/api/queue", json={"media_ids": ids})
    monkeypatch.setattr(replace, "free_space_ok", lambda *a, **k: False)
    pool = app.state.pool
    pool._wanted["cpu"] = 1
    t = threading.Thread(target=pool._loop, args=("cpu", 0), daemon=True)
    t.start()
    for _ in range(100):
        if pool.paused.wait(0.1):
            break
    pool._stop.set()
    t.join(10)
    rows = app.state.db.query("SELECT status, message FROM jobs")
    assert pool.paused.is_set() and {r["status"] for r in rows} == {"queued"}
    assert any("free space" in (r["message"] or "") for r in rows)
