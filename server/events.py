"""Notices changes on the computer, so state is read when it changes instead of
every second.

Nothing here carries state: a notification only says "look again". The readers
stay the source of truth, and each also has a slower backup reading in case a
notification is missed.
"""

import asyncio
import contextlib
import logging
import os
import re
import threading

from gi.repository import Gio, GLib

from . import bus

AUDIO_COMMAND = ("pactl", "subscribe")
# Devices and the default selection only. Every wpctl call creates "client"
# events, so reacting to those would re-read the volume forever.
_AUDIO_CHANGE = re.compile(r" on (sink|source|server|card) #")

PROPERTIES = "org.freedesktop.DBus.Properties"
MPRIS = "org.mpris.MediaPlayer2"
MPRIS_PATH = "/org/mpris/MediaPlayer2"
START_TIMEOUT = 5

log = logging.getLogger("phone-remote")


def is_audio_change(line):
    return _AUDIO_CHANGE.search(line) is not None


async def follow_audio(on_change, on_listening, command=AUDIO_COMMAND):
    """Call on_change for each audio device change, until the watcher exits."""
    process = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        # pactl translates its messages; the pattern expects English.
        env={**os.environ, "LC_ALL": "C"},
    )
    try:
        on_listening()
        while line := await process.stdout.readline():
            if is_audio_change(line.decode(errors="replace")):
                on_change()
    finally:
        if process.returncode is None:
            process.kill()
        await process.wait()


class BusSignals:
    """Receives D-Bus signals with a GLib main loop on its own thread.

    The server runs an asyncio loop, which does not dispatch GLib signals.
    """

    def __init__(self, on_media, on_lock, system_bus=bus.SYSTEM):
        self._on_media = on_media
        self._on_lock = on_lock
        self._system_bus = system_bus
        self._loop = None
        self._thread = None
        self._error = None

    def _subscriptions(self, session_path):
        none = Gio.DBusSignalFlags.NONE

        def media(*_):
            self._on_media()

        def shield(_connection, _sender, _path, _interface, _signal, parameters, *_):
            self._on_lock(parameters.unpack()[0])

        def session(*_):
            self._on_lock(None)  # something changed; read to find out what

        return (
            (self._system_bus, "org.freedesktop.login1", PROPERTIES, "PropertiesChanged",
             session_path, None, none, session),
            (bus.SESSION, "org.gnome.ScreenSaver", "org.gnome.ScreenSaver", "ActiveChanged",
             "/org/gnome/ScreenSaver", None, none, shield),
            (bus.SESSION, None, PROPERTIES, "PropertiesChanged", MPRIS_PATH, None, none, media),
            (bus.SESSION, None, f"{MPRIS}.Player", "Seeked", MPRIS_PATH, None, none, media),
            # Players appearing and quitting.
            (bus.SESSION, "org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged",
             "/org/freedesktop/DBus", MPRIS, Gio.DBusSignalFlags.MATCH_ARG0_NAMESPACE, media),
        )

    def start(self, session_path):
        ready = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(session_path(), ready), daemon=True)
        self._thread.start()
        if not ready.wait(START_TIMEOUT) or self._error:
            self.stop()
            raise OSError(f"cannot receive D-Bus signals: {self._error or 'timed out'}")

    def _run(self, session_path, ready):
        context = GLib.MainContext.new()
        # Signals are delivered to whichever context is current when subscribing,
        # so this has to be made current on this thread first.
        context.push_thread_default()
        made = []
        try:
            self._loop = GLib.MainLoop.new(context, False)
            for kind, *rule in self._subscriptions(session_path):
                connection = Gio.bus_get_sync(kind, None)
                made.append((connection, connection.signal_subscribe(*rule)))
            # Reported from inside the running loop: quit() on a loop that has
            # not started yet would be forgotten and the thread would never end.
            source = GLib.idle_source_new()
            source.set_callback(lambda *_: ready.set() or False)
            source.attach(context)
            self._loop.run()
        except Exception as error:
            self._error = error
        finally:
            for connection, subscription in made:
                connection.signal_unsubscribe(subscription)
            context.pop_thread_default()
            ready.set()

    def stop(self):
        if self._loop is not None:
            self._loop.quit()
        if self._thread is not None:
            self._thread.join(timeout=2)


class NoChanges:
    """Used when nothing can be watched: everything is then read each time."""

    audio_alive = signals_alive = False

    def connect(self, on_audio, on_media, on_lock):
        pass

    @contextlib.asynccontextmanager
    async def watching(self):
        yield


class Changes:
    """Runs the watchers while at least one phone is connected."""

    def __init__(self, session_path, audio_command=AUDIO_COMMAND, signals=BusSignals):
        self.audio_alive = False
        self.signals_alive = False
        self._session_path = session_path
        self._audio_command = audio_command
        self._make_signals = signals
        self._on_audio = self._on_media = self._on_lock = lambda *_: None
        self._watchers = 0
        self._lock = asyncio.Lock()
        self._audio_task = None
        self._signals = None

    def connect(self, on_audio, on_media, on_lock):
        self._on_audio, self._on_media, self._on_lock = on_audio, on_media, on_lock

    @contextlib.asynccontextmanager
    async def watching(self):
        async with self._lock:
            if self._watchers == 0:
                try:
                    await self._start()
                except BaseException:
                    self._stop()
                    raise
            self._watchers += 1
        try:
            yield
        finally:
            self._watchers -= 1
            if self._watchers == 0:
                self._stop()

    async def _start(self):
        listening = asyncio.Event()
        self._audio_task = asyncio.create_task(self._watch_audio(listening))
        await listening.wait()  # or it has failed

        loop = asyncio.get_running_loop()

        def from_thread(callback):
            def post(*args):
                if not loop.is_closed():
                    loop.call_soon_threadsafe(callback, *args)

            return post

        self._signals = self._make_signals(
            from_thread(lambda: self._on_media()), from_thread(lambda active: self._on_lock(active))
        )
        try:
            await asyncio.to_thread(self._signals.start, self._session_path)
            self.signals_alive = True
        except Exception as error:
            log.warning("%s; checking for changes every second instead", error)

    async def _watch_audio(self, listening):
        def started():
            self.audio_alive = True
            listening.set()

        try:
            await follow_audio(lambda: self._on_audio(), started, self._audio_command)
        except OSError as error:
            log.warning("cannot watch volume changes (%s); reading every second instead", error)
        finally:
            # A watcher being replaced must not switch off its successor.
            if self._audio_task is asyncio.current_task():
                self.audio_alive = False
            listening.set()

    def _stop(self):
        # Synchronous, so it completes even while the caller is being cancelled.
        if self._audio_task is not None:
            self._audio_task.cancel()
            self._audio_task = None
        if self._signals is not None:
            self._signals.stop()
            self._signals = None
        self.audio_alive = self.signals_alive = False
