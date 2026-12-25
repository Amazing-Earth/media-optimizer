"""Don't convert: the video stays in the library, hidden from the lists, and is never queued by itself."""
from test_e2e import _media, _setup

from mediaopt import batch, jobs


def test_dont_convert_hides_the_video_without_removing_it(app_env, library):
    app, client, lib_id = _setup(app_env, library)
    db, m = app.state.db, _media(client, "Test Movie")
    before = client.get("/api/media", params={"kind": "movies"}).json()
    r = client.post("/api/media/keep-as-is", json={"media_ids": [m["id"]]}).json()
    assert r == {"ok": True, "count": 1, "cancelled": 0}

    after = client.get("/api/media", params={"kind": "movies"}).json()
    assert m["id"] not in [x["id"] for x in after["items"]]
    assert after["counts"]["all"] == before["counts"]["all"] - 1 and after["counts"]["kept"] == 1
    hidden = client.get("/api/media", params={"kind": "movies", "status": "kept"}).json()
    assert [x["id"] for x in hidden["items"]] == [m["id"]] and hidden["items"][0]["keep_as_is"] == 1
    assert db.one("SELECT missing FROM media_files WHERE id=?", (m["id"],))["missing"] == 0  # still in the library

    # Never queued by itself: not by Convert, a whole library, the watcher or Batch Convert.
    assert jobs.enqueue(db, [m["id"]])["skipped"] == [{"media_id": m["id"], "reason": "marked Don't convert"}]
    r = client.post("/api/queue", json={"library_id": lib_id, "only_eligible": True})
    assert m["id"] not in [j["media_id"] for j in db.query("SELECT media_id FROM jobs")], r.text
    assert m["id"] not in [x["id"] for x in batch.plan(db)["items"]]

    client.post("/api/media/keep-as-is", json={"media_ids": [m["id"]], "keep": False})
    assert m["id"] in [x["id"] for x in client.get("/api/media", params={"kind": "movies"}).json()["items"]]
    assert jobs.enqueue(db, [m["id"]])["added"]


def test_tv_series_show_how_long_converting_them_takes(app_env, library):
    app, client, _ = _setup(app_env, library, kind="tv", sub="TV")
    db = app.state.db
    eps = db.query("SELECT m.id, m.duration_s, m.fps, l.profile FROM media_files m JOIN libraries l "
                   "ON l.id=m.library_id ORDER BY m.id")
    db.execute("UPDATE media_files SET status='eligible', est_size_bytes=1, keep_as_is=0")
    db.execute("UPDATE media_files SET sample_profile=?, sample_fps=? WHERE id=?",
               (eps[0]["profile"], 240.0, eps[0]["id"]))
    show = client.get("/api/tv/series").json()[0]
    each = eps[0]["duration_s"] * (eps[0]["fps"] or 24) / 240
    other = eps[1]["duration_s"] * (eps[1]["fps"] or 24) / 240  # the measured episode's speed
    assert show["to_convert"] == 2 and show["measured"] == 1
    assert abs(show["est_seconds"] - (each + other)) <= 1

    db.execute("UPDATE media_files SET keep_as_is=1 WHERE id=?", (eps[1]["id"],))
    show = client.get("/api/tv/series").json()[0]
    assert show["to_convert"] == 1 and abs(show["est_seconds"] - each) <= 1
    db.execute("UPDATE media_files SET sample_fps=NULL")
    assert client.get("/api/tv/series").json()[0]["est_seconds"] is None  # nothing measured here yet
