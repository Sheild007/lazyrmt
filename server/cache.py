"""Readings that are repeated only when something may have changed."""

import asyncio
import time


class Cached:
    """Remembers a reading until invalidate() is called or it grows too old.

    max_age is a function because it depends on whether change notifications are
    working: while they are not, it returns zero and every call reads afresh.
    """

    def __init__(self, read, max_age, clock=time.monotonic):
        self._read = read
        self._max_age = max_age
        self._clock = clock
        self._lock = asyncio.Lock()
        self._changes = 0  # calls to invalidate()
        self._covered = -1  # how many of them the current value reflects
        self.value = None
        self.read_at = float("-inf")

    def invalidate(self):
        self._changes += 1

    async def get(self):
        async with self._lock:
            old = self._clock() - self.read_at >= self._max_age()
            if old or self._covered != self._changes:
                # Noted before reading: a change that arrives during the read
                # may be missing from it, so it has to cause another one.
                changes = self._changes
                self.value = await self._read()
                self._covered, self.read_at = changes, self._clock()
            return self.value


def advance(players, seconds):
    """Move the position of playing media on by the time since it was read.

    MPRIS players do not announce their position while playing:
    https://specifications.freedesktop.org/mpris-spec/latest/Player_Interface.html#Property:Position
    """
    moved = []
    for player in players:
        if player["playing"]:
            position = player["position"] + seconds * player.get("rate", 1.0)
            if player["length"]:
                position = min(position, player["length"])
            player = {**player, "position": position}
        moved.append(player)
    return moved
