"""Pause now: running steps freeze where they are and carry on from the same point."""
import os
import subprocess
import sys
import threading
import time

import pytest
from conftest import HAVE_ENGINES
from test_e2e import _media, _setup

from mediaopt import freeze, jobs


def _sleeper(seconds: float = 30) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-c", f"import time; time.sleep({seconds})"])


def _end(p: subprocess.Popen) -> None:
    freeze.set_frozen(p, False)
    p.kill()
    p.wait()


def test_freezing_twice_needs_one_resume():
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1)"])
    try:
        freeze.set_frozen(p, True)
        freeze.set_frozen(p, True)
        assert freeze.is_frozen(p)
        time.sleep(2)
        assert p.poll() is None  # frozen, so it did not end
        freeze.set_frozen(p, False)
        assert not freeze.is_frozen(p)
        assert p.wait(timeout=15) == 0
    finally:
        if p.poll() is None:
            _end(p)


def test_time_limit_leaves_out_frozen_time():
    p = _sleeper()
    late = threading.Event()
    try:
        freeze.set_frozen(p, True)
        deadline = freeze.Deadline(p, 1.0, late.set, tick=0.1)
        time.sleep(2)
        assert not late.is_set()
        freeze.set_frozen(p, False)
        assert late.wait(5)
        deadline.cancel()
    finally:
        _end(p)


def test_cancelled_time_limit_never_fires():
    p = _sleeper()
    late = threading.Event()
    try:
        freeze.Deadline(p, 0.3, late.set, tick=0.05).cancel()
        time.sleep(1)
        assert not late.is_set()
    finally:
        _end(p)


def test_pause_now_and_resume(app_env):
    _, client = app_env
    r = client.post("/api/system/pause?paused=true").json()
    assert r == {"paused": True, "paused_now": False}
    r = client.post("/api/system/pause?paused=true&now=true").json()
    assert r == {"paused": True, "paused_now": True}
    s = client.get("/api/system/status").json()
    assert s["paused"] and s["paused_now"]
    assert client.post("/api/system/pause?paused=false").json() == {"paused": False, "paused_now": False}


def test_pause_now_freezes_every_helper_program(app_env):
    app, _ = app_env
    pool = app.state.pool
    helper, encoder = _sleeper(), _sleeper()
    try:
        pool._register(1, helper)
        with pool._lock:
            pool._procs[2] = pool._encoders[2] = encoder
        pool.hold("someone is watching")  # a hold only freezes conversions
        assert freeze.is_frozen(encoder) and not freeze.is_frozen(helper)
        pool.pause_now(True)
        assert freeze.is_frozen(encoder) and freeze.is_frozen(helper)
        late = _sleeper()
        pool._register(3, late)  # started while paused: frozen at once
        assert freeze.is_frozen(late)
        pool.pause_now(False)
        assert freeze.is_frozen(encoder) and not freeze.is_frozen(helper) and not freeze.is_frozen(late)
        pool.hold(None)
        assert not freeze.is_frozen(encoder)
        assert not pool.paused.is_set()
        _end(late)
    finally:
        with pool._lock:
            pool._procs.clear()
            pool._encoders.clear()
        _end(helper)
        _end(encoder)


@pytest.mark.skipif(not HAVE_ENGINES, reason="engines not installed")
def test_paused_conversion_carries_on(app_env, library):
    app, client, _ = _setup(app_env, library)
    pool, m = app.state.pool, _media(client, "Test Movie")
    client.post("/api/queue", json={"media_ids": [m["id"]]})
    job = jobs.claim_next(app.state.db, "cpu", lambda j: True)
    t = threading.Thread(target=pool.run_job, args=(job,))
    end = time.time() + 60
    t.start()
    while not pool._encoders and t.is_alive() and time.time() < end:
        time.sleep(0.02)
    client.post("/api/system/pause?paused=true&now=true")
    out = client.get(f"/api/jobs/{job['id']}").json()["output_path"]
    time.sleep(1)
    size = os.path.getsize(out) if os.path.exists(out) else 0
    time.sleep(3)
    assert t.is_alive()
    assert (os.path.getsize(out) if os.path.exists(out) else 0) == size  # nothing written while paused
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] in ("preparing", "converting", "verifying")
    client.post("/api/system/pause?paused=false")
    t.join(120)
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "review_required"
    assert pool._encoders == {} and not pool.frozen
