"""The readings for the live graphs."""
import sys
import time

import pytest

from mediaopt import sysload

GOT = {"cpu": 131.26, "read": 1e6, "write": 2e6,
       "share_read": {r"\\nas\m": 5e6, r"\\nas\n": 1e6, "_Total": 6e6}, "share_write": {"_Total": 0.0},
       "in": {"lan": 8e6, "virtual": 8e6, "wifi": 0.0}, "out": {"lan": 1e6, "virtual": 0.0}}


class Fake:
    def __init__(self, got=GOT):
        self.got, self.collected = got, 0

    def collect(self):
        self.collected += 1

    def read(self):
        return self.got


def _none():
    raise OSError("no driver")


def _broken():
    class Card:
        def read(self):
            raise OSError("the card fell off the bus")
    return Card()


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(sysload, "PRIME", 0)


def test_readings():
    r = sysload.Monitor(Fake, lambda: None).read()
    assert r["cpu"] == {"percent": 100.0}  # boosted cores count for more than 100
    assert r["disk"] == {"read": 1000000, "write": 2000000, "share_read": 6000000, "share_write": 0}
    assert r["network"] == {"in": 8000000, "out": 1000000}  # only the busiest adapter
    assert r["gpu"] is None


@pytest.mark.parametrize("counters, gpu", [(_none, _none), (lambda: Fake({}), _broken)])
def test_missing_parts_are_null(counters, gpu):
    r = sysload.Monitor(counters, gpu).read()
    assert (r["cpu"], r["disk"], r["network"], r["gpu"]) == (None, None, None, None)


def test_pages_share_a_reading_and_a_break_measures_again(monkeypatch):
    fake, now = Fake(), [100.0]
    monkeypatch.setattr(sysload.time, "monotonic", lambda: now[0])
    m = sysload.Monitor(lambda: fake, _none)
    for step, collected in ((0, 2), (0.5, 2), (1, 3), (60, 5)):
        now[0] += step
        m.read()
        assert fake.collected == collected


def test_missing_driver_is_not_tried_again():
    tries = []

    def gpu():
        tries.append(1)
        raise OSError
    m = sysload.Monitor(Fake, gpu)
    m.read()
    m._at = 0
    m.read()
    assert tries == [1]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows counters")
def test_this_computer(app_env):
    _, client = app_env
    client.get("/api/system/load")
    time.sleep(1)
    r = client.get("/api/system/load").json()[-1]
    assert 0 <= r["cpu"]["percent"] <= 100 and 0 < r["memory"]["used"] < r["memory"]["total"]
    assert r["gpu"] is None or r["gpu"]["name"]


def test_measuring_goes_on_while_no_page_is_looking(monkeypatch):
    monkeypatch.setattr(sysload, "MIN_GAP", 0)
    monkeypatch.setattr(sysload, "EVERY", 0.05)
    monkeypatch.setattr(sysload, "KEEP", 0.6)
    m = sysload.Monitor(Fake, _none)
    assert len(m.history()) == 1  # something to show at once
    time.sleep(0.4)  # the page is out of sight
    ages = [r["ago"] for r in m.history()]
    assert len(ages) >= 4 and ages == sorted(ages, reverse=True)
    assert max(a - b for a, b in zip(ages, ages[1:], strict=False)) < 0.3  # no gap
    end = time.monotonic() + 5
    while m._measuring and time.monotonic() < end:
        time.sleep(0.05)
    assert not m._measuring  # nobody asked for a while
    assert m.history() and m._measuring  # and starts again


def test_old_readings_are_left_out(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(sysload.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(sysload.threading, "Thread", lambda **k: type("T", (), {"start": lambda self: None})())
    m = sysload.Monitor(Fake, _none)
    m.history()
    now[0] += 30
    m._measure()
    assert [r["ago"] for r in m.history()] == [30, 0]
    now[0] += 40
    assert [r["ago"] for r in m.history()] == [40]
