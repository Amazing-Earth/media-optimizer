"""The web UI route must never serve files from outside frontend/dist."""
from pathlib import Path
from urllib.parse import quote

import pytest

from mediaopt.api.app import _static_file

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "frontend" / "dist"
README = ROOT / "README.md"


@pytest.mark.parametrize("requested", [
    README.as_posix(),                                  # C:/... on Windows, /... elsewhere
    str(README),                                        # native separators
    "../../README.md",
    "..\\..\\README.md",
    "//127.0.0.1/share/README.md",
])
def test_outside_dist_gets_index(app_env, requested):
    _, client = app_env
    assert README.is_file()
    r = client.get("/" + quote(requested, safe="").replace(".", "%2E"))
    assert r.status_code == 200
    assert r.content == (DIST / "index.html").read_bytes()


def test_assets_mount_refuses_traversal(app_env):
    """/assets is served by Starlette's StaticFiles, which has its own check."""
    _, client = app_env
    assert client.get("/assets/%2E%2E/%2E%2E/%2E%2E/README.md").status_code == 404


def test_files_inside_dist_and_app_routes_still_work(app_env):
    _, client = app_env
    assert client.get("/favicon.svg").content == (DIST / "favicon.svg").read_bytes()
    movies = client.get("/movies")
    assert movies.content == (DIST / "index.html").read_bytes()
    assert movies.headers.get("cache-control") == "no-cache"
    assert client.get("/api/nope").status_code == 404


def test_suspicious_paths_refused_before_filesystem_access(tmp_path, monkeypatch):
    def no_fs(*a, **k):
        raise AssertionError("filesystem touched")
    monkeypatch.setattr(Path, "is_file", no_fs)
    for p in ("//host/share/x", "\\\\host\\share\\x", "C:/x", "C:x", "/etc/passwd", "../x", "a\0b"):
        assert _static_file(tmp_path, p) is None
