"""Files whose full path is longer than Windows' old 260-character limit (found with a downloaded season folder)."""
import shutil
import sys
from pathlib import Path

import pytest
from conftest import HAVE_ENGINES
from test_e2e import _run_next

from mediaopt import longpaths

windows = pytest.mark.skipif(sys.platform != "win32", reason="the limit is Windows' own")


def test_prefix_is_added_and_removed():
    short = r"C:\Media\Movie.mkv"
    assert longpaths.native(short) == short
    long_local = "C:\\Media\\" + "A" * 250 + "\\Movie.mkv"
    long_unc = "\\\\server\\share\\" + "B" * 250 + "\\Movie.mkv"
    if sys.platform == "win32":
        assert longpaths.native(long_local) == "\\\\?\\" + long_local
        assert longpaths.native(long_unc) == "\\\\?\\UNC\\server\\share\\" + "B" * 250 + "\\Movie.mkv"
        assert longpaths.native(Path(long_local)) == "\\\\?\\" + long_local
    assert longpaths.plain("\\\\?\\UNC\\server\\share\\x.mkv") == "\\\\server\\share\\x.mkv"
    assert longpaths.plain("\\\\?\\C:\\x.mkv") == "C:\\x.mkv"


def _deep(library: Path) -> tuple[Path, Path]:
    """The test movie, moved to a folder and name that together pass 300 characters."""
    root = library / ("Downloads" + ".LONG.FOLDER.NAME" * 7)
    folder = root / ("Test.Movie.2020.2160p.BluRay.REMUX" + ".ENG.ITA.GER" * 6)
    source = next((library / "Movies").rglob("Test Movie*.mkv"))
    target = folder / (folder.name + ".mkv")
    assert len(str(target)) > 300
    Path(longpaths.native(str(folder))).mkdir(parents=True)
    shutil.move(str(source), longpaths.native(str(target)))
    shutil.rmtree(library / "Movies")
    return root, target


@windows
@pytest.mark.skipif(not HAVE_ENGINES, reason="needs HandBrakeCLI, ffmpeg and ffprobe")
def test_a_long_path_is_scanned_converted_and_replaced(app_env, library):
    app, client = app_env
    root, target = _deep(library)
    r = client.post("/api/libraries", json={"name": "Other", "kind": "other", "root_path": str(root),
                                            "profile": "storage_saver", "min_savings_pct": 10})
    assert r.status_code == 201, r.text
    st = app.state.scanner.scan(r.json()["id"])
    assert (st.found, st.errors, st.probed) == (1, 0, 1), st.problem
    m = client.get("/api/media", params={"q": "Test.Movie"}).json()["items"][0]
    assert m["path"] == str(target) and m["duration_s"] > 0  # stored as people write it
    assert [x["id"] for x in client.get("/api/media", params={"kind": "other"}).json()["items"]] == [m["id"]]
    assert client.get("/api/system/status").json()["library_kinds"] == ["other"]  # shows the Other videos page

    assert client.post("/api/queue", json={"media_ids": [m["id"]]}).json()["added"]
    job = _run_next(app)
    assert job["status"] == "review_required", (job["message"] or "") + (job["log"] or "")[-2000:]
    r = client.post(f"/api/jobs/{job['id']}/approve")
    assert r.status_code == 200, r.text
    final = r.json()["final"]
    assert len(final) > 260 and Path(longpaths.native(final)).stat().st_size > 0
    assert client.get(f"/api/media/{m['id']}").json()["video_codec"] == "hevc"


@windows
def test_a_scan_that_cannot_read_files_says_so(app_env, library, monkeypatch):
    app, client = app_env
    r = client.post("/api/libraries", json={"name": "Movies", "kind": "movies", "root_path": str(library / "Movies"),
                                            "profile": "storage_saver", "min_savings_pct": 10})

    def broken(*_a, **_k):
        raise OSError("[WinError 3] The system cannot find the path specified")
    monkeypatch.setattr(app.state.scanner, "_process", broken)
    st = app.state.scanner.scan(r.json()["id"])
    assert st.errors == st.found > 0 and "cannot find the path" in st.problem
    assert client.get("/api/scans").json()[0]["problem"] == st.problem
