"""Stopping the app during a job: nothing keeps running, and the job starts again later."""
import subprocess
import sys
import time
from pathlib import Path

import pytest
from conftest import HAVE_ENGINES, ROOT
from test_mediaservers import _media, _setup

from mediaopt import jobs, worker
from mediaopt.engines import verify


@pytest.mark.skipif(not HAVE_ENGINES, reason="engines not installed")
@pytest.mark.parametrize("phase", ["converting", "verifying"])
def test_stopping_requeues_the_running_job(app_env, library, monkeypatch, phase):
    app, client, _ = _setup(app_env, library)
    pool, m = app.state.pool, _media(client, "Test Movie")
    if phase == "verifying":  # a check that would run for a minute
        def slow(path, ffmpeg, mode, duration, register, progress, **_kw):
            p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            register(p)
            p.wait()
            register(None)
            return False, "ended"
        monkeypatch.setattr(verify, "decode_check", slow)
    pool._running = True
    client.put("/api/settings/gpu_workers", json={"value": 0})
    client.post("/api/queue", json={"media_ids": [m["id"]]})
    job = client.get("/api/queue").json()[0]["id"]
    status = lambda: client.get(f"/api/jobs/{job}").json()["status"]  # noqa: E731
    end = time.time() + 60
    while not (status() == phase and pool._procs) and time.time() < end:
        time.sleep(0.02)
    proc = pool._procs[job]
    started = time.time()
    pool.stop()
    assert time.time() - started < 15
    assert proc.poll() is not None and not any(t.is_alive() for t in pool._threads)
    assert status() == phase
    assert jobs.recover_after_restart(app.state.db) == 1 and status() == "queued"
    assert Path(m["path"]).exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_locked_output_is_retried_and_never_ends_the_worker(app_env, tmp_path):
    import threading
    f = tmp_path / "job.mkv"
    f.write_bytes(b"x")
    h = open(f, "rb")  # noqa: SIM115
    with pytest.raises(PermissionError):
        worker._remove(f, seconds=0.3)
    threading.Timer(0.5, h.close).start()
    worker._remove(f, seconds=10)
    assert not f.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_helper_programs_end_with_the_app():
    code = ("import subprocess, sys, os; from mediaopt.__main__ import _end_children_with_us as e; e(); "
            "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], "
            "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); print(p.pid, flush=True); os._exit(1)")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT / "backend")
    pid = r.stdout.strip()
    assert pid.isdigit(), r.stderr
    time.sleep(1)
    assert pid not in subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
