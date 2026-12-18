"""The overview on the Subtitles page, and finding subtitles for many videos. The site is a fake."""
import io
import zipfile
from pathlib import Path

import httpx
import pytest
from conftest import HAVE_ENGINES
from test_e2e import _media, _setup
from test_find_subtitles import SubSourceSite

from mediaopt import suboverview
from mediaopt.providers.base import QuotaExhausted

needs_engines = pytest.mark.skipif(not HAVE_ENGINES, reason="engines not installed")
URL = "/api/subtitles/overview"


def _zip(text):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("a.srt", text)
    return out.getvalue()


def _groups(client, **params):
    r = client.get(URL, params=params)
    assert r.status_code == 200, r.text
    return {k: (v["count"], v["ready"]) for k, v in r.json()["groups"].items()}


# ---- counting ------------------------------------------------------------------------
@pytest.fixture
def rows(app_env, tmp_path):
    """Videos that exist only in the database. Returns a function that adds one with these subtitles."""
    app, client = app_env
    (tmp_path / "m").mkdir()
    lib = client.post("/api/libraries", json={"name": "a", "kind": "movies", "root_path": str(tmp_path / "m")}).json()
    db = app.state.db

    def add(title, *subs, **media):
        path = str(tmp_path / "m" / f"{title}.mkv")
        fields = {"library_id": lib["id"], "path": path, "rel_path": f"{title}.mkv", "title": title, "size_bytes": 1,
                  "mtime_ns": 1, "probe_json": "{}", **media}
        mid = db.execute(f"INSERT INTO media_files({','.join(fields)}) VALUES ({','.join('?' * len(fields))})",
                         tuple(fields.values())).lastrowid
        for n, s in enumerate(subs):
            row = {"media_id": mid, "kind": "embedded", "stream_index": n, "language": "eng", "codec": "x",
                   "is_text": 1, **s}
            db.execute(f"INSERT INTO subtitles({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                       tuple(row.values()))
        return mid
    return add


def test_each_video_is_in_one_group(app_env, rows):
    _, client = app_env
    picture = {"is_text": 0, "status": "image"}
    rows("Picture", picture, {"language": "ita"})
    rows("Picture no tag", {**picture, "language": None})
    rows("None")
    rows("Other language", {"language": "fra"}, {**picture, "language": "ita"})
    rows("Only forced", {"forced": 1})
    rows("Unchecked", {}, picture)
    rows("Failed check", {"status": "needs_review"})
    rows("Being checked", {"status": "syncing"}, {"status": "queued"})
    rows("In line", {"status": "queued"})
    rows("Synced", {"status": "in_sync"}, {"status": "found"})
    rows("Gone", missing=1)
    rows("Unreadable", probe_error="x")
    assert _groups(client) == {"picture": (2, 2), "missing": (3, 3), "unchecked": (4, 1), "synced": (1, 1)}
    r = client.get(URL).json()
    assert r["group"] == "picture" and [i["title"] for i in r["items"]] == ["Picture", "Picture no tag"]
    assert r["jobs"] == {"attention": 1, "active": 3, "waiting": 2, "done": 1}
    assert r["bulk"] is None and r["total"] == 10
    r = client.get(URL, params={"group": "unchecked", "limit": 3}).json()
    assert [(i["title"], i["state"]) for i in r["items"]] == [
        ("Being checked", "busy"), ("Failed check", "attention"), ("In line", "waiting")]


def test_language_setting(app_env, rows):
    _, client = app_env
    rows("Film", {"language": "ita"}, {"is_text": 0, "language": "fra"})
    for code, group in (("ita", "unchecked"), ("fra", "picture"), ("deu", "missing")):
        assert client.put("/api/settings/subtitle_languages", json={"value": [code, "eng"]}).status_code == 200
        assert client.get(URL).json()["group"] == group
    assert client.get(URL, params={"language": "fra"}).json()["group"] == "picture"
    assert client.get(URL, params={"language": "klingon"}).status_code == 400
    for bad in ("eng", None, [], ["klingon"], ["eng", "eng"], [["eng"]], 3):
        assert client.put("/api/settings/subtitle_languages", json={"value": bad}).status_code == 400


def test_searched_before_is_left_out(app_env, rows):
    _, client = app_env
    request = {"kind": "sidecar", "stream_index": None, "path": "x.srt", "origin": "online", "request": "{}"}
    rows("Tried", {**request, "status": "not_found"})
    rows("Failed", {**request, "status": "failed"})  # the site did not answer, so it may be tried again
    rows("Busy", {**request, "status": "queued"})
    assert _groups(client)["missing"] == (3, 1)


# ---- many at once, with the real sync check --------------------------------------------
@pytest.fixture
def site(app_env, library):
    """Subtitles taken from the clips that had them; three films are left without text."""
    folder = library / "Subtitles"
    late = (folder / "Late Subs (2024)" / "Late Subs (2024).en.srt").read_text(encoding="utf-8")
    for f in folder.rglob("*.srt"):
        f.unlink()
    app, client, _ = _setup(app_env, library, sub="Subtitles", min_savings_pct=0)
    fake = SubSourceSite()
    p = app.state.pool.subsource
    p._http, p._sleep = httpx.Client(transport=httpx.MockTransport(fake)), lambda s: None
    p.set_key("good-key")
    fake.late = late
    return app, client, fake


@needs_engines
def test_find_for_all(site):
    app, client, fake = site
    files = {m["title"]: Path(m["path"]) for m in client.get("/api/media").json()["items"]}
    before = {t: p.stat().st_mtime_ns for t, p in files.items()}
    count = _groups(client)["missing"][0]
    assert count >= 3
    fake.movie(3, "Late Subs")  # the only film the site knows
    fake.sub(1, _zip(fake.late), release=["Right"])
    assert client.post("/api/subtitles/find-all", json={"group": "synced"}).status_code == 422
    assert client.post("/api/subtitles/find-all", json={"group": "picture"}).status_code == 409
    r = client.post("/api/subtitles/find-all", json={"group": "missing", "embed": True})
    assert r.json() == {"queued": count}
    assert client.post("/api/subtitles/find-all", json={"group": "missing"}).status_code == 409  # already running
    assert _groups(client)["missing"] == (count, 0) and not fake.calls
    # One chosen by hand goes first.
    late = _media(client, "Late Subs")["id"]
    other = _media(client, "Good Subs")["id"]
    app.state.db.execute("DELETE FROM subtitles WHERE media_id=?", (other,))
    app.state.db.execute("INSERT INTO subtitles(media_id, kind, path, language, codec, is_text, origin, status, "
                         "request, updated_at) VALUES (?,'sidecar','y.srt','eng','subrip',1,'subsource','queued','[]',"
                         "datetime('now','+1 hour'))", (other,))
    app.state.subs.run_next()
    assert client.get(f"/api/media/{other}/subtitles").json()[0]["status"] == "needs_review"
    while app.state.subs.run_next():
        pass
    b = client.get(URL).json()["bulk"]
    assert (b["running"], b["total"], b["done"], b["saved"], b["stopped"]) == (False, count, count - 1, 1, None)
    s = next(x for x in client.get(f"/api/media/{late}/subtitles").json() if x["origin"])
    assert s["status"] == "synced" and s["embed"] == 1 and Path(s["path"]).name == "Late Subs (2024).en.srt"
    assert Path(s["path"]).is_file()
    groups = _groups(client)
    assert groups["synced"][0] == 1 and groups["missing"] == (count - 1, 0)  # the others were tried
    assert {t: p.stat().st_mtime_ns for t, p in files.items()} == before


@needs_engines
def test_no_downloads_left_stops_the_rest(site, monkeypatch):
    app, client, fake = site
    for n, t in enumerate(("Late Subs", "Good Subs", "Wrong Subs", "Embedded Subs"), 1):
        fake.movie(n, t)
    fake.sub(1, _zip(fake.late))

    def used_up(c):
        raise QuotaExhausted("no downloads left today")
    monkeypatch.setattr(app.state.pool.subsource, "download", used_up)
    count = client.post("/api/subtitles/find-all", json={"group": "missing"}).json()["queued"]
    app.state.subs.run_next()
    b = client.get(URL).json()["bulk"]
    assert not b["running"] and b["saved"] == 0 and b["stopped"] == "SubSource: no downloads left today"
    assert _groups(client)["missing"] == (count, count)  # nothing counts as tried
    assert not app.state.subs.run_next()


@needs_engines
def test_a_site_that_keeps_failing_is_left_alone(site):
    app, client, fake = site
    fake.fail = [httpx.Response(500) for _ in range(99)]
    count = client.post("/api/subtitles/find-all", json={"group": "missing"}).json()["queued"]
    while app.state.subs.run_next():
        pass
    b = client.get(URL).json()["bulk"]
    assert "HTTP 500" in b["stopped"] and len(fake.calls) <= 12  # three films, not all of them
    assert _groups(client)["missing"] == (count, count)


def test_needs_a_source_and_can_be_stopped(app_env, rows):
    app, client = app_env
    ids = [rows(f"Film {n}") for n in range(3)]
    r = client.post("/api/subtitles/find-all", json={"group": "missing"})
    assert r.status_code == 409 and "no subtitle source" in r.json()["detail"]
    app.state.pool.subsource.set_key("good-key")
    client.post("/api/subtitles/find-all", json={"group": "missing"})
    assert client.post("/api/subtitles/cancel").status_code == 200
    b = client.get(URL).json()["bulk"]
    assert not b["running"] and b["stopped"] == "You stopped it."
    assert suboverview.ready(app.state.db, "eng", "missing") == ids


def test_stop_while_a_site_is_asked(app_env, rows, monkeypatch):
    """A stop that comes during the search is not forgotten, and the page says what is being done."""
    app, client = app_env
    ids = [rows(f"Film {n}") for n in range(3)]
    p = app.state.pool.subsource
    p.set_key("good-key")
    client.post("/api/subtitles/find-all", json={"group": "missing"})
    assert client.get(URL).json()["now"] is None
    seen = []

    def search(query):
        seen.append(client.get(URL).json())
        client.post("/api/subtitles/cancel")
        seen.append(client.get(URL).json())
        return iter(())
    monkeypatch.setattr(p, "search", search)
    assert app.state.subs.run_next()
    now = seen[0]["now"]
    assert now["media_id"] == ids[0] and now["progress"] == {"part": None, "eta_s": None, "step": "searching"}
    assert [x["state"] for x in seen[0]["items"]] == ["busy", "waiting", "waiting"]
    assert seen[1]["bulk"]["running"] and seen[1]["bulk"]["stopped"] == "You stopped it."
    r = client.get(URL).json()
    assert r["now"] is None and (r["bulk"]["running"], r["bulk"]["done"], r["bulk"]["stopped"]) == (
        False, 1, "You stopped it.")
    assert not app.state.subs.run_next()


def test_sync_all_takes_only_this_language(app_env, rows):
    app, client = app_env
    rows("A", {}, {"language": "fra"}, {"language": None})
    rows("B", {"status": "in_sync"})
    rows("C", {"language": "fra"})
    assert client.post("/api/subtitles/sync-all").json() == {"queued": 2, "skipped": 0}
    assert {r["language"] for r in app.state.db.query("SELECT language FROM subtitles WHERE status='queued'")} \
        == {"eng", None}
    client.post("/api/subtitles/cancel")
    assert _groups(client)["unchecked"] == (1, 1)
    assert client.get(URL).json()["jobs"] == {"attention": 0, "active": 0, "waiting": 0, "done": 1}


@needs_engines
def test_find_for_the_movies_being_converted(site):
    """The Convert window looks only for the chosen movies, and skips those that have a text subtitle."""
    app, client, fake = site
    from mediaopt import suboverview
    late = _media(client, "Late Subs")["id"]
    good = next(r["id"] for r in suboverview.videos(app.state.db, "eng") if r["group"] in ("unchecked", "synced"))
    assert client.post("/api/subtitles/find-all", json={}).status_code == 422
    assert client.post("/api/subtitles/find-all", json={"media_ids": [good]}).status_code == 409  # has text
    r = client.post("/api/subtitles/find-all", json={"media_ids": [late, good], "embed": True})
    assert r.json() == {"queued": 1}
    b = client.get(URL).json()["bulk"]
    assert (b["running"], b["total"]) == (True, 1)
