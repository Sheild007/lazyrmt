"""Decides whether the phone may currently send input to the laptop.

uinput events go to whatever is on screen, including the lock screen, the
login screen of another user, or a text console. The guard fails closed:
anything other than a confirmed unlocked, active session blocks input.
"""

import asyncio
import contextlib
import os
import time

from . import bus

# While change notifications arrive, a lock made at the computer blocks the
# phone as soon as it is announced, and a reading this often backs that up.
BACKSTOP_INTERVAL = 1.0
# Without notifications, reading is the only way to notice a lock.
POLL_INTERVAL = 0.25
# A reading older than this counts as unknown, e.g. if reading stalls. It has to
# be comfortably longer than BACKSTOP_INTERVAL.
STALE_AFTER = 2.5

LOGIN = "org.freedesktop.login1"


class SessionReader:
    """Reads lock state from systemd-logind and the GNOME screen shield."""

    def __init__(self):
        self._path = None

    def _find_session(self):
        # Looked up by user because a systemd user service does not itself
        # belong to a login session.
        (sessions,) = bus.call(
            bus.SYSTEM, LOGIN, "/org/freedesktop/login1", f"{LOGIN}.Manager", "ListSessions"
        )
        for _, uid, _, _, path in sessions:
            if uid != os.getuid():
                continue
            properties = bus.get_all(bus.SYSTEM, LOGIN, path, f"{LOGIN}.Session")
            if properties["Class"] == "user" and properties["Type"] in ("wayland", "x11"):
                return path
        raise LookupError("no graphical session for this user")

    @property
    def session_path(self):
        if self._path is None:
            self._path = self._find_session()
        return self._path

    def is_locked(self):
        try:
            session = bus.get_all(bus.SYSTEM, LOGIN, self.session_path, f"{LOGIN}.Session")
        except Exception:
            self._path = None  # the session id changes after logging in again
            raise
        if not session["Active"] or session["LockedHint"]:
            return True
        (shield_up,) = bus.call(
            bus.SESSION,
            "org.gnome.ScreenSaver",
            "/org/gnome/ScreenSaver",
            "org.gnome.ScreenSaver",
            "GetActive",
        )
        return shield_up


class LockGuard:
    def __init__(self, read_locked, on_block=lambda: None, clock=time.monotonic,
                 interval=lambda: POLL_INTERVAL):
        self._interval = interval
        self._nudged = asyncio.Event()
        self._blocks = 0
        self._read_locked = read_locked
        self._on_block = on_block
        self._clock = clock
        self._locked = True
        self._checked = float("-inf")
        self._watchers = 0

    def input_allowed(self):
        return not self._locked and self._clock() - self._checked <= STALE_AFTER

    def nudge(self):
        """Read again now: something about the session changed."""
        self._nudged.set()

    def block(self):
        self._blocks += 1
        was_allowed = not self._locked
        self._locked = True
        if was_allowed:
            self._on_block()

    async def refresh(self):
        blocks = self._blocks
        try:
            locked = bool(await asyncio.to_thread(self._read_locked))
        except Exception:
            locked = True
        self._checked = self._clock()
        if locked:
            self.block()
        elif blocks == self._blocks:
            # Otherwise something blocked input while this was being read, and
            # "unlocked" is already out of date.
            self._locked = False

    @contextlib.asynccontextmanager
    async def watching(self):
        """Keep the state current while a phone is connected."""
        self._watchers += 1
        try:
            await self.refresh()
            yield
        finally:
            self._watchers -= 1

    async def run(self):
        # Nothing is read while no phone is connected, which saves battery. The
        # state then goes stale, and stale already means blocked.
        while True:
            if self._watchers:
                self._nudged.clear()  # first, so a change during the read counts
                await self.refresh()
            try:
                await asyncio.wait_for(self._nudged.wait(), self._interval())
            except asyncio.TimeoutError:
                pass
