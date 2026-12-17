"""Bringing the copy that was started by hand into the installed app."""
import json

import pytest

from mediaopt import movein
from mediaopt.db import Database
from mediaopt.replace import Journal

DRIVES = {"M": r"\\nas\h"}


def _library(db, root, name="Films", when="2026-12-16 10:00:00"):
    return db.execute("INSERT INTO libraries(name, kind, root_path, created_at) VALUES (?,'movies',?,?)",
                      (name, root, when)).lastrowid


def _video(db, lib, path, **more):
    row = {"library_id": lib, "path": path, "rel_path": "x", "size_bytes": 1, "mtime_ns": 1,
           "scanned_at": "2026-12-16 10:00:00", **more}
    return db.execute(f"INSERT INTO media_files({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                      list(row.values())).lastrowid


def _job(db, media, status, when, **more):
    row = {"media_id": media, "profile": "balanced", "status": status, "position": 1, "created_at": when, **more}
    return db.execute(f"INSERT INTO jobs({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                      list(row.values())).lastrowid


@pytest.fixture
def places(tmp_path):
    old, main = tmp_path / "local" / "MediaOptimizer", tmp_path / "program data" / "MediaOptimizer"
    old.mkdir(parents=True)
    main.mkdir(parents=True)
    return old, main


def _by_hand(old):
    """A copy with one library, a finished conversion, one waiting for approval and own settings."""
    db = Database(old / movein.DB)
    lib = _library(db, r"M:\Media\Movies")
    key = db.execute("INSERT INTO profiles(name, data) VALUES ('Mine', '{\"a\": 1}')").lastrowid
    done = _video(db, lib, r"M:\Media\Movies\A\A.mkv", status="completed", converted_at="2026-12-15",
                  converted_with="Maximum Quality")
    _job(db, done, "completed", "2026-12-15 10:00:00", profile=f"custom_{key}", finished_at="2026-12-15 11:00:00")
    waiting = _video(db, lib, r"M:\Media\Movies\B\B.mkv", status="review_required")
    out = old / "work" / "B.mkv"
    out.parent.mkdir()
    out.write_bytes(b"result")
    _job(db, waiting, "review_required", "2026-12-16 12:00:00", output_path=str(out))
    db.execute("INSERT INTO settings(key, value) VALUES ('default_profile', '\"maximum_quality\"')")
    return db


def _open(main):
    return Database(main / movein.DB)


def test_nothing_to_do(places):
    old, main = places
    assert movein.bring_in(old, main) is None
    assert movein.bring_in(main, main) is None
    assert not list(main.iterdir())


@pytest.mark.parametrize("service", [None, "empty"])
def test_everything_moves(places, service):
    old, main = places
    if service:
        s = _open(main)
        s.execute("INSERT INTO settings(key, value) VALUES ('x', '1')")
        s.close()
    _by_hand(old).close()
    journal = Journal("j", 1, r"M:\a", str(old / "work" / "B.mkv"), "s", "b", "f", "auto_recovery", None, 1, 1)
    (old / "journal").mkdir()
    (old / "journal" / "j.json").write_text(json.dumps(journal.__dict__), encoding="utf-8")

    text = movein.bring_in(old, main)
    assert "now used here" in text
    db = _open(main)
    assert db.one("SELECT root_path r FROM libraries")["r"] == r"M:\Media\Movies"
    assert db.one("SELECT converted_at a, converted_with w FROM media_files WHERE status='completed'") \
        == {"a": "2026-12-15", "w": "Maximum Quality"}
    out = db.one("SELECT output_path p FROM jobs WHERE status='review_required'")["p"]
    assert out == str(main / "work" / "B.mkv") and open(out, "rb").read() == b"result"
    assert json.loads((main / "journal" / "j.json").read_text())["output"] == out
    assert json.loads(db.one("SELECT value v FROM settings WHERE key=?", (movein.NOTICE,))["v"]) == text
    db.close()
    # Both earlier databases are kept, and it happens only once.
    assert len(list((main / "backups").glob("my-account-*.db"))) == 1
    assert len(list((main / "backups").glob("service-*.db"))) == bool(service)
    assert len(list(old.glob("mediaopt-moved-*.db"))) == 1 and (old / "work" / "B.mkv").exists()
    assert movein.bring_in(old, main) is None


def test_a_cut_off_move_can_be_repeated(places, monkeypatch):
    old, main = places
    s = _open(main)
    _library(s, r"D:\Service")
    s.close()
    _by_hand(old).close()
    real = movein.os.replace

    def fail(a, b):
        if str(b).endswith(movein.DB):
            raise OSError("power cut")
        real(a, b)
    monkeypatch.setattr(movein.os, "replace", fail)
    with pytest.raises(OSError):
        movein.bring_in(old, main)
    assert (old / movein.DB).exists()
    monkeypatch.undo()
    assert movein.bring_in(old, main)
    db = _open(main)
    assert db.one("SELECT COUNT(*) n FROM libraries")["n"] == 2 and db.one("SELECT COUNT(*) n FROM jobs")["n"] == 2
    db.close()


def test_empty_copy_does_not_replace_the_service(places):
    old, main = places
    s = _open(main)
    _library(s, r"D:\Films")
    s.close()
    Database(old / movein.DB).close()
    assert "had no libraries" in movein.bring_in(old, main)
    db = _open(main)
    assert db.one("SELECT root_path r FROM libraries")["r"] == r"D:\Films"
    db.close()


@pytest.mark.parametrize("newest", ["by hand", "service"])
def test_both_used(places, newest):
    """The same folder by letter and by network address is one library. Nothing is lost, whichever is kept."""
    old, main = places
    _by_hand(old).close()
    s = _open(main)
    key = s.execute("INSERT INTO profiles(name, data) VALUES ('Mine', '{\"a\": 2}')").lastrowid
    s.execute("INSERT INTO settings(key, value) VALUES ('default_profile', '\"balanced\"')")
    lib = _library(s, r"\\NAS\h\Media\Movies")
    a = _video(s, lib, r"\\NAS\h\Media\Movies\A\A.mkv", status="eligible")
    _video(s, lib, r"\\NAS\h\Media\Movies\C\C.mkv")
    when = "2026-12-01 10:00:00" if newest == "by hand" else "2027-01-01 10:00:00"
    _job(s, a, "rejected", when, profile=f"custom_{key}", finished_at=when)
    shows = _library(s, r"D:\Shows", "Shows")
    _video(s, shows, r"D:\Shows\e1.mkv")
    s.close()

    text = movein.bring_in(old, main, DRIVES)
    assert ("started by hand were" if newest == "by hand" else "background service were") in text
    db = _open(main)
    root = r"M:\Media\Movies" if newest == "by hand" else r"\\NAS\h\Media\Movies"
    assert {x["root_path"] for x in db.query("SELECT root_path FROM libraries")} == {root, r"D:\Shows"}
    names = [m["path"].rpartition("\\")[2] for m in db.query("SELECT path FROM media_files ORDER BY path")]
    assert sorted(names) == ["A.mkv", "B.mkv", "C.mkv", "e1.mkv"]
    assert db.one("SELECT converted_at a, status s FROM media_files WHERE path LIKE '%A.mkv'") \
        == {"a": "2026-12-15", "s": "completed"}
    history = {j["status"]: j["profile"] for j in db.query("SELECT status, profile FROM jobs")}
    assert set(history) == {"completed", "rejected", "review_required"}
    # Two profiles called "Mine" stay two, and each conversion still points to its own.
    data = {st: json.loads(db.one("SELECT data FROM profiles WHERE id=?", (p.removeprefix("custom_"),))["data"])["a"]
            for st, p in history.items() if p.startswith("custom_")}
    assert data == {"completed": 1, "rejected": 2}
    renamed = db.one("SELECT name, data FROM profiles WHERE name LIKE '%(my account)'")
    assert json.loads(renamed["data"])["name"] == renamed["name"]
    assert db.one("SELECT status s FROM media_files WHERE path LIKE '%B.mkv'")["s"] == "review_required"
    want = "maximum_quality" if newest == "by hand" else "balanced"
    assert json.loads(db.one("SELECT value v FROM settings WHERE key='default_profile'")["v"]) == want
    assert not db.query("PRAGMA foreign_key_check")
    db.close()


def test_network_paths_for_the_service(places):
    old, _ = places
    db = _by_hand(old)
    db.execute("INSERT INTO settings(key, value) VALUES ('integration_radarr', ?)",
               (json.dumps({"url": "http://x", "mappings": [{"remote": "/m", "local": r"M:\Media\Movies"}]}),))
    _library(db, r"MM\x")
    movein.use_network_paths(db, DRIVES)
    assert {x["root_path"] for x in db.query("SELECT root_path FROM libraries")} == {r"\\nas\h\Media\Movies", r"MM\x"}
    assert db.one("SELECT path p FROM media_files ORDER BY id")["p"] == r"\\nas\h\Media\Movies\A\A.mkv"
    c = json.loads(db.one("SELECT value v FROM settings WHERE key='integration_radarr'")["v"])
    assert c["mappings"][0]["local"] == r"\\nas\h\Media\Movies"
    db.close()
