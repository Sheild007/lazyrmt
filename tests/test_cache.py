import asyncio

import pytest

from lazyrmt.cache import Cached, advance


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


class Reader:
    def __init__(self):
        self.reads = 0

    async def __call__(self):
        self.reads += 1
        return self.reads


def make(max_age=30):
    clock, reader = Clock(), Reader()
    return Cached(reader, lambda: max_age, clock=clock), reader, clock


async def test_reads_once_until_something_changes():
    cached, reader, _ = make()
    assert [await cached.get() for _ in range(3)] == [1, 1, 1]
    cached.invalidate()
    assert [await cached.get() for _ in range(2)] == [2, 2]


async def test_reads_again_when_old():
    cached, _, clock = make(max_age=5)
    await cached.get()
    clock.now += 4.9
    assert await cached.get() == 1
    clock.now += 0.2
    assert await cached.get() == 2


async def test_without_notifications_every_call_reads():
    cached, _, _ = make(max_age=0)
    assert [await cached.get() for _ in range(3)] == [1, 2, 3]


async def test_a_change_during_a_read_causes_another():
    clock = Clock()
    reads = []

    async def read():
        reads.append(1)
        if len(reads) == 1:
            cached.invalidate()
        return len(reads)

    cached = Cached(read, lambda: 30, clock=clock)
    assert await cached.get() == 1
    assert await cached.get() == 2
    assert await cached.get() == 2


async def test_a_failed_read_is_retried():
    attempts = []

    async def read():
        attempts.append(1)
        if len(attempts) == 1:
            raise OSError("no audio yet")
        return "ok"

    cached = Cached(read, lambda: 30)
    with pytest.raises(OSError):
        await cached.get()
    assert await cached.get() == "ok"


async def test_simultaneous_callers_share_one_read():
    reader = Reader()
    cached = Cached(reader, lambda: 30)
    assert await asyncio.gather(cached.get(), cached.get(), cached.get()) == [1, 1, 1]


def player(**changes):
    return {"playing": True, "position": 10.0, "length": 100.0, "rate": 1.0, **changes}


@pytest.mark.parametrize(
    "state, expected",
    [
        (player(), 13.0),
        (player(playing=False), 10.0),
        (player(rate=2.0), 16.0),
        (player(position=99.0), 100.0),
        (player(length=0), 13.0),  # a live stream has no length
    ],
)
def test_position_moves_only_while_playing(state, expected):
    before = dict(state)
    assert advance([state], 3)[0]["position"] == expected
    assert state == before  # the cached reading is left alone
