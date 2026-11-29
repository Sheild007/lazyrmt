import asyncio
import os

import pytest

from server import bus, guard
from server.guard import STALE_AFTER, LockGuard, SessionReader


class Clock:
    now = 50.0

    def __call__(self):
        return self.now


def make_guard(readings, blocked=None, clock=None):
    def read():
        value = readings.pop(0)
        if isinstance(value, Exception):
            raise value
        return value

    return LockGuard(read, on_block=lambda: blocked.append(1) if blocked is not None else None,
                     clock=clock or Clock())


def test_blocked_before_the_first_reading():
    assert not make_guard([]).input_allowed()


async def test_follows_the_session_and_reports_each_new_block():
    blocked = []
    lock_guard = make_guard([False, True, True, False], blocked)
    seen = []
    for _ in range(4):
        await lock_guard.refresh()
        seen.append(lock_guard.input_allowed())
    assert seen == [True, False, False, True]
    assert len(blocked) == 1


async def test_unreadable_state_blocks():
    blocked = []
    lock_guard = make_guard([False, OSError("bus gone")], blocked)
    await lock_guard.refresh()
    await lock_guard.refresh()
    assert not lock_guard.input_allowed()
    assert blocked == [1]


async def test_old_reading_blocks():
    clock = Clock()
    lock_guard = make_guard([False], clock=clock)
    await lock_guard.refresh()
    clock.now += STALE_AFTER + 0.1
    assert not lock_guard.input_allowed()


async def test_block_takes_effect_at_once():
    lock_guard = make_guard([False])
    await lock_guard.refresh()
    lock_guard.block()
    assert not lock_guard.input_allowed()


async def test_state_is_only_read_while_a_phone_is_connected(monkeypatch):
    monkeypatch.setattr(guard, "POLL_INTERVAL", 0.01)
    reads = []
    lock_guard = LockGuard(lambda: reads.append(1) or False)
    task = asyncio.create_task(lock_guard.run())
    await asyncio.sleep(0.05)
    assert reads == [] and not lock_guard.input_allowed()
    async with lock_guard.watching():
        assert lock_guard.input_allowed()  # read before anything is accepted
        await asyncio.sleep(0.05)
    seen = len(reads)
    await asyncio.sleep(0.05)
    assert seen > 1 and len(reads) <= seen + 1
    task.cancel()


def fake_bus(monkeypatch, *, active=True, hint=False, shield=False, kind="wayland"):
    def call(_bus, name, path, interface, method, *args):
        if method == "ListSessions":
            return ([("3", os.getuid(), "me", "seat0", "/session/3")],)
        assert method == "GetActive"
        return (shield,)

    def get_all(*_):
        return {"Active": active, "LockedHint": hint, "Class": "user", "Type": kind}

    monkeypatch.setattr(bus, "call", call)
    monkeypatch.setattr(guard.bus, "get_all", get_all)


@pytest.mark.parametrize(
    "state, locked",
    [({}, False), ({"active": False}, True), ({"hint": True}, True), ({"shield": True}, True)],
)
def test_session_reader(monkeypatch, state, locked):
    fake_bus(monkeypatch, **state)
    assert SessionReader().is_locked() is locked


def test_session_reader_fails_without_a_graphical_session(monkeypatch):
    fake_bus(monkeypatch, kind="tty")
    with pytest.raises(LookupError):
        SessionReader().is_locked()
