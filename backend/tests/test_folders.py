"""The folder picker and the first-start window."""
import os
import sys

import pytest

from mediaopt import folders


@pytest.mark.parametrize("name, kind", [
    ("Movies", "movies"), ("4K Films", "movies"), ("TV Shows", "tv"), ("Anime", "tv"), ("TV", "tv"),
    ("Filmstrip", None), ("TV Movies", None), ("Music", None)])
def test_kind_from_the_name(name, kind):
    assert folders.guess_kind(name) == kind


def _tree(root, *names):
    for n in names:
        (root / n).mkdir(parents=True)


def test_listing(app_env, tmp_path):
    _, client = app_env
    media = tmp_path / "Media"
    _tree(media, "TV Shows", "movies", "Music", ".hidden", "$RECYCLE.BIN")
    (media / "file.mkv").write_bytes(b"x")
    r = client.post("/api/folders", json={"path": str(media)}).json()
    assert [f["name"] for f in r["folders"]] == ["movies", "Music", "TV Shows"]  # folders only, in order
    assert [f["name"] for f in r["parts"]] == ["movies", "TV Shows"] and r["parent"] == str(tmp_path)
    assert client.post("/api/folders", json={"path": str(media / "Music")}).json()["parts"] == []
    for bad in (str(tmp_path / "nope"), str(media / "file.mkv"), "Movies"):
        assert client.post("/api/folders", json={"path": bad}).status_code == 400
    assert client.post("/api/folders", json={}).json()["folders"]  # the drives
    assert "TV Shows" not in client.get("/api/folders", params={"path": str(media)}).text


@pytest.mark.parametrize("path", ["..", r"C:\Media\..\Windows", "C:/Media/../..", "Movies", "a\0b", r"C:Movies"])
def test_odd_paths_are_refused(app_env, path, monkeypatch):
    _, client = app_env
    with monkeypatch.context() as m:
        m.setattr(os, "scandir", lambda p: pytest.fail(f"opened {p}"))
        assert client.post("/api/folders", json={"path": path}).status_code == 400


@pytest.mark.skipif(sys.platform != "win32", reason="Windows drives")
def test_service_uses_the_network_address(app_env, tmp_path, monkeypatch):
    app, client = app_env
    (app.state.settings.data_dir / "drives.txt").write_text("q=\\\\box\\share\\\nbad\nz=C:\\x\n", encoding="utf-8-sig")
    ask = lambda p: client.post("/api/folders", json={"path": p})  # noqa: E731
    assert not any("box" in f["path"] for f in ask(None).json()["folders"])  # not a service: own drives are enough
    monkeypatch.setenv("MEDIAOPT_SERVICE", "1")
    opened = []

    def refuse(path):
        opened.append(path)
        raise PermissionError(path)
    with monkeypatch.context() as m:
        m.setattr(os, "scandir", refuse)
        drive = {"path": r"\\box\share", "name": r"Q: (\\box\share)", "network": True, "kind": None}
        assert drive in ask(None).json()["folders"]
        answer = ask(r"Q:\Films").json()["detail"]
        assert opened == [r"\\box\share\Films"] and r"\\box\share\Films" in answer and "Windows account" in answer
        assert "network address" in ask(r"Y:\Films").json()["detail"]


def test_suggestions_skip_network_drives(tmp_path, monkeypatch):
    local, away = tmp_path / "c", tmp_path / "m"
    _tree(local, "Movies", "Media/TV", "Media/Music", "Plex", "Windows", "Games")
    _tree(away, "Movies")
    monkeypatch.setattr(folders, "roots", lambda: [{"path": str(local), "name": "C:", "network": False},
                                                   {"path": str(away), "name": "M:", "network": True}])
    assert [(f["name"], f["kind"]) for f in folders.suggestions()] == [("TV", "tv"), ("Movies", "movies")]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows drives")
def test_drives_are_listed_without_opening_them(monkeypatch):
    monkeypatch.setattr(os, "scandir", lambda p: pytest.fail(f"opened {p}"))
    assert os.environ["SystemDrive"].upper() in [r["name"].upper() for r in folders.roots()]


def test_welcome_is_remembered(app_env):
    _, client = app_env
    assert "welcome_done" not in client.get("/api/settings").json()
    assert client.put("/api/settings/welcome_done", json={"value": "yes"}).status_code == 400
    client.put("/api/settings/welcome_done", json={"value": True})
    assert client.get("/api/settings").json()["welcome_done"] is True
