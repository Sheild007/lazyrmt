import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest

from lazyrmt.events import Changes, follow_audio, is_audio_change

ROOT = Path(__file__).parent.parent
PRIVATE_BUS = "/usr/bin/dbus-run-session"


@pytest.mark.parametrize(
    "line",
    [
        "Event 'change' on sink #51",
        "Event 'change' on source #52",
        "Event 'change' on server #4294967295",
        "Event 'new' on card #45",
    ],
)
def test_device_changes_count(line):
    assert is_audio_change(line)


@pytest.mark.parametrize(
    "line",
    [
        "Event 'new' on client #4668",  # caused by our own wpctl calls
        "Event 'change' on sink-input #98",
        "Event 'change' on source-output #7",
        "Got SIGINT, exiting.",
        "",
    ],
)
def test_other_events_are_ignored(line):
    assert not is_audio_change(line)


def script(*lines, then=""):
    printed = "; ".join(f'echo "{line}"' for line in lines)
    return ("sh", "-c", f"{printed}; {then}".strip("; "))


async def test_follow_audio_reports_changes_until_the_watcher_exits():
    seen = []
    command = script("Event 'change' on sink #1", "Event 'new' on client #2")
    await follow_audio(lambda: seen.append("change"), lambda: seen.append("up"), command)
    assert seen == ["up", "change"]


class FakeSignals:
    made = []

    def __init__(self, on_media, on_lock):
        self.on_media, self.on_lock = on_media, on_lock
        self.running = False
        FakeSignals.made.append(self)

    def start(self, session_path):
        self.running = True

    def stop(self):
        self.running = False


@pytest.fixture
def signals():
    FakeSignals.made = []
    return FakeSignals.made


def changes(command=("sleep", "30"), factory=FakeSignals):
    return Changes(lambda: "/session/1", audio_command=command, signals=factory)


async def test_watchers_run_only_while_someone_is_connected(signals):
    watched = changes()
    async with watched.watching():
        async with watched.watching():
            assert watched.audio_alive and watched.signals_alive
        assert watched.audio_alive and signals[0].running
    assert not watched.audio_alive and not watched.signals_alive
    assert len(signals) == 1 and not signals[0].running
    async with watched.watching():
        await asyncio.sleep(0.05)  # the replaced watcher finishes meanwhile
        assert watched.audio_alive


async def test_signals_arrive_on_the_event_loop(signals):
    watched = changes()
    seen = []
    watched.connect(lambda: None, lambda: seen.append("media"), seen.append)
    async with watched.watching():
        await asyncio.to_thread(signals[0].on_media)
        await asyncio.to_thread(signals[0].on_lock, True)
        await asyncio.sleep(0)
    assert seen == ["media", True]


@pytest.mark.parametrize("command", [("/nonexistent/pactl",), ("true",)])
async def test_a_missing_or_dying_audio_watcher_is_not_trusted(signals, command):
    watched = changes(command)
    async with watched.watching():
        await asyncio.sleep(0.2)
        assert not watched.audio_alive


async def test_failing_signals_are_not_trusted():
    class Broken(FakeSignals):
        def start(self, session_path):
            raise OSError("no bus")

    watched = changes(factory=Broken)
    async with watched.watching():
        assert not watched.signals_alive


@pytest.mark.skipif(not os.path.exists(PRIVATE_BUS), reason="needs dbus-run-session")
def test_real_signals_on_a_private_bus():
    """Own the watched names on a throwaway bus and emit what they would."""
    code = """
import time
from gi.repository import Gio, GLib
from lazyrmt import bus
from lazyrmt.events import BusSignals

def own(name):
    bus.call(bus.SESSION, "org.freedesktop.DBus", "/org/freedesktop/DBus",
             "org.freedesktop.DBus", "RequestName", "su", (name, 0))

seen = []
signals = BusSignals(lambda: seen.append("media"), seen.append, system_bus=bus.SESSION)
signals.start(lambda: "/org/freedesktop/login1/session/_1")
connection = Gio.bus_get_sync(bus.SESSION, None)

def emit(path, interface, member, signature, values):
    connection.emit_signal(None, path, interface, member, GLib.Variant(signature, values))
    connection.flush_sync(None)
    time.sleep(0.2)

own("org.freedesktop.login1"); own("org.gnome.ScreenSaver")
own("org.mpris.MediaPlayer2.test"); time.sleep(0.2)
changed = ("(sa{sv}as)", ("x", {}, []))
emit("/org/gnome/ScreenSaver", "org.gnome.ScreenSaver", "ActiveChanged", "(b)", (True,))
emit("/org/freedesktop/login1/session/_1", "org.freedesktop.DBus.Properties", "PropertiesChanged", *changed)
emit("/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "PropertiesChanged", *changed)
emit("/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", "Seeked", "(x)", (5,))
signals.stop()
assert not signals._thread.is_alive()
print(seen)
"""
    result = subprocess.run(
        [PRIVATE_BUS, "--", sys.executable, "-c", code],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    # a player appearing, the shield, the session, then two media signals
    assert result.stdout.strip() == "['media', True, None, 'media', 'media']"
