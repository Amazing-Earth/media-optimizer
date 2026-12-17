"""Upgrades, the packaged program's special cases, and the engine setup script."""
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import ROOT

from mediaopt import db as db_mod
from mediaopt import engines
from mediaopt.config import Settings
from mediaopt.db import MIGRATIONS, Database, NewerDatabase
from mediaopt.engines import subsync


def test_upgrade_backs_up_and_keeps_data(tmp_path, monkeypatch):
    path = tmp_path / "mediaopt.db"
    monkeypatch.setattr(db_mod, "MIGRATIONS", MIGRATIONS[:4])
    old = Database(path)
    old.execute("INSERT INTO libraries(name, kind, root_path) VALUES ('Films','movies','x')")
    old.close()
    assert not (tmp_path / "backups").exists()  # nothing to save on a first start
    monkeypatch.setattr(db_mod, "MIGRATIONS", MIGRATIONS)
    new = Database(path)
    assert new.one("SELECT name, auto_optimize a FROM libraries") == {"name": "Films", "a": 0}
    new.close()
    [backup] = (tmp_path / "backups").iterdir()
    assert backup.name.startswith("mediaopt-v4-")
    saved = sqlite3.connect(backup)
    assert saved.execute("SELECT name FROM libraries").fetchone() == ("Films",)
    assert saved.execute("SELECT MAX(version) FROM schema_version").fetchone() == (4,)
    saved.close()
    Database(path).close()  # an ordinary start makes no backup
    assert len(list((tmp_path / "backups").iterdir())) == 1


def test_only_recent_backups_are_kept(tmp_path, monkeypatch):
    path, folder = tmp_path / "mediaopt.db", tmp_path / "backups"
    monkeypatch.setattr(db_mod, "MIGRATIONS", MIGRATIONS[:1])
    Database(path).close()
    folder.mkdir()
    for n in range(8):
        f = folder / f"mediaopt-v0-{n}.db"
        f.write_bytes(b"")
        os.utime(f, (n, n))
    monkeypatch.setattr(db_mod, "MIGRATIONS", MIGRATIONS)
    Database(path).close()
    names = sorted(f.name for f in folder.iterdir())
    assert len(names) == 5 and names[:4] == [f"mediaopt-v0-{n}.db" for n in (4, 5, 6, 7)]


def test_older_app_refuses_a_newer_database(tmp_path):
    d = Database(tmp_path / "x.db")
    d.execute("INSERT INTO schema_version VALUES (999)")
    d.close()
    with pytest.raises(NewerDatabase):
        Database(tmp_path / "x.db")


def test_packaged_program_paths(tmp_path, monkeypatch):
    exe = tmp_path / "MediaOptimizer.exe"
    tool = tmp_path / "tools" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    tool.parent.mkdir()
    tool.write_bytes(b"")
    monkeypatch.delenv("MEDIAOPT_WEB_DIR", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "_internal"), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert engines.find_executable("ffmpeg") == str(tool)
    assert Settings(data_dir=tmp_path).web_dir == tmp_path / "_internal" / "web"
    seen = []
    monkeypatch.setattr(subsync, "_run", lambda cmd, *a: seen.append(cmd) or "")
    subsync._ffsubsync(["a", "b"], None)
    assert seen == [[str(exe), "--ffsubsync", "a", "b"]]


def test_service_explains_mapped_drives(app_env, monkeypatch):
    _, client = app_env
    body = {"name": "m", "kind": "movies", "root_path": "Q:\\Movies"}
    assert "network address" not in client.post("/api/libraries", json=body).json()["detail"]
    monkeypatch.setenv("MEDIAOPT_SERVICE", "1")
    detail = client.post("/api/libraries", json=body).json()["detail"]
    assert "network address" in detail and "\\\\Server\\Share\\Movies" in detail


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_command_line():
    run = lambda *a: subprocess.run([sys.executable, "-m", "mediaopt", *a], capture_output=True, text=True,  # noqa: E731
                                    cwd=ROOT / "backend")
    assert run("--version").stdout.strip()
    assert "usage" in run("service", "explode").stderr
    assert "Only the installed program" in run("service", "install").stderr


@pytest.mark.skipif(not shutil.which("powershell"), reason="Windows PowerShell only")
def test_engine_setup_copies_this_users_programs(tmp_path):
    """Runs the real script with a PATH that has only stand-in programs, and no winget."""
    mine = tmp_path / "mine"
    mine.mkdir()
    for name in ("HandBrakeCLI", "ffmpeg", "ffprobe"):
        (mine / f"{name}.exe").write_bytes(name.encode())
    script = (ROOT / "packaging" / "setup-engines.ps1").read_text(encoding="utf-8")
    # Pretend nothing is installed for all users, whatever this computer has.
    script = script.replace("if (Test-Path -LiteralPath $file) { return $file }", "")
    (tmp_path / "s.ps1").write_text(script, encoding="utf-8")
    system = Path(os.environ["SystemRoot"]) / "System32"
    env = {**os.environ, "PATH": f"{mine};{system};{system / 'WindowsPowerShell' / 'v1.0'}"}
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(tmp_path / "s.ps1"), "-ToolsDir",
           str(tmp_path / "my tools")]
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert {f.name: f.read_bytes() for f in (tmp_path / "my tools").iterdir()} == {
        "HandBrakeCLI.exe": b"HandBrakeCLI", "ffmpeg.exe": b"ffmpeg", "ffprobe.exe": b"ffprobe"}
    assert subprocess.run(cmd, env=env, capture_output=True, text=True).stdout.count("found") == 2
    (mine / "ffprobe.exe").unlink()
    shutil.rmtree(tmp_path / "my tools")
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    assert r.returncode == 1 and "Gyan.FFmpeg: could not be installed" in r.stdout
