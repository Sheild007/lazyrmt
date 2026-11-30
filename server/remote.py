"""Turns messages from the phone into actions on the laptop."""

import asyncio
import contextlib
import math
import time

from .cache import Cached, advance
from .events import NoChanges
from .switcher import AppSwitcher

# Largest pointer or scroll step in one message; anything bigger is a bug or an
# attempt to misbehave. Arbitrary, far above a real finger movement.
MAX_STEP = 2000
MAX_TEXT = 2000
MAX_CHORD = 5
MAX_QUERY = 500
# Time for GNOME's overview to appear before typing into it. The animation takes
# about a quarter of a second; the rest is margin.
OVERVIEW_DELAY = 0.35

# Everything else needs an unlocked laptop, so a new action is blocked on the
# lock screen unless someone deliberately adds it here.
ALLOWED_WHILE_LOCKED = frozenset({"volume", "mute", "mic_mute", "media", "seek"})
AUDIO_ACTIONS = frozenset({"volume", "mute", "mic_mute"})
MEDIA_ACTIONS = frozenset({"media", "seek"})
# Seconds a reading is trusted while change notifications are working, in case
# one is missed. Reading the volume starts two processes, so it waits longest.
AUDIO_BACKSTOP = 30
MEDIA_BACKSTOP = 5


class Remote:
    def __init__(self, virtual_input, audio, guard, media, assets, apps, desktop, changes=None):
        self.input = virtual_input
        self.audio = audio
        self.guard = guard
        self.media = media
        self.assets = assets
        self.apps = apps
        self.desktop = desktop
        self.switcher = AppSwitcher(virtual_input, desktop)
        self.changes = changes or NoChanges()
        self._audio_state = Cached(
            audio.state, lambda: AUDIO_BACKSTOP if self.changes.audio_alive else 0
        )
        self._players = Cached(
            # D-Bus calls block, so they run outside the event loop.
            lambda: asyncio.to_thread(media.players),
            lambda: MEDIA_BACKSTOP if self.changes.signals_alive else 0,
        )
        self.changes.connect(
            on_audio=self._audio_state.invalidate,
            on_media=self._players.invalidate,
            on_lock=self._lock_changed,
        )
        self._actions = {
            "move": self._move,
            "scroll": self._scroll,
            "button": self._button,
            "click": self._click,
            "key": self._key,
            "text": self._text,
            "volume": self._volume,
            "mute": self._mute,
            "mic_mute": self._mic_mute,
            "media": self._media,
            "seek": self._seek,
            "apps": self._apps,
            "launch": self._launch,
            "search": self._search,
            "web_search": self._web_search,
            "window": self._window,
            "brightness": self._brightness,
            "power": self._power,
            "switcher": self._switcher,
        }

    async def handle(self, message):
        """Run one action.

        Returns False if the lock guard refused it, a message for the phone if
        the action has an answer, and True otherwise.
        """
        if not isinstance(message, dict) or message.get("t") not in self._actions:
            raise ValueError("unknown action")
        kind = message["t"]
        if kind not in ALLOWED_WHILE_LOCKED and not self.guard.input_allowed():
            return False
        if kind != "switcher":
            # With Alt still held, a click or a typed letter would do something
            # quite different, so anything else abandons the switcher first.
            self.switcher.cancel()
        answer = await self._actions[kind](message)
        # Show the effect of our own action without waiting to be told.
        if kind in AUDIO_ACTIONS:
            self._audio_state.invalidate()
        elif kind in MEDIA_ACTIONS:
            self._players.invalidate()
        return answer or True

    def release(self):
        """Let go of everything, e.g. after a phone disconnects."""
        # Cancel first: merely releasing Alt would switch apps.
        self.switcher.cancel()
        self.input.release_all()

    @contextlib.asynccontextmanager
    async def watching(self):
        """Keep state current while a phone is connected."""
        async with self.changes.watching():
            # Anything may have changed while nobody was watching. The lock is
            # read only after the watchers listen, so nothing slips in between.
            self._audio_state.invalidate()
            self._players.invalidate()
            async with self.guard.watching():
                yield

    def _lock_changed(self, shield_up):
        if shield_up:
            self.guard.block()  # at once, without waiting for a reading
        else:
            self.guard.nudge()

    async def state(self):
        state = {"locked": not self.guard.input_allowed()}
        try:
            state["audio"] = await self._audio_state.get()
        except (OSError, ValueError):
            state["audio"] = None
        try:
            players = await self._players.get()
            state["media"] = advance(players, time.monotonic() - self._players.read_at)
        except Exception:
            state["media"] = []
        try:
            state["brightness"] = self.desktop.brightness()
        except (OSError, ValueError):
            state["brightness"] = None
        return state

    async def _move(self, message):
        self.input.move(_step(message, "dx"), _step(message, "dy"))

    async def _scroll(self, message):
        self.input.scroll(_step(message, "dx"), _step(message, "dy"))

    async def _button(self, message):
        self.input.button(message.get("button"), message.get("down") is True)

    async def _click(self, message):
        self.input.click(message.get("button", "left"))

    async def _key(self, message):
        keys = message.get("keys")
        if not isinstance(keys, list) or not 0 < len(keys) <= MAX_CHORD:
            raise ValueError("keys must be a short list")
        self.input.tap(*keys)

    async def _text(self, message):
        """Apply an edit made on the phone: delete from the end, then type."""
        backspaces = message.get("backspace", 0)
        text = message.get("insert", "")
        if not isinstance(backspaces, int) or not 0 <= backspaces <= MAX_TEXT:
            raise ValueError("bad backspace count")
        if not isinstance(text, str) or len(text) > MAX_TEXT:
            raise ValueError("text is too long")
        for _ in range(backspaces):
            if not self.guard.input_allowed():
                return
            await self.input.press_slowly("backspace")
        if text:
            await self.input.type_text(text, still_allowed=self.guard.input_allowed)

    async def _volume(self, message):
        await self.audio.set_volume(_number(message, "level"))

    async def _mute(self, message):
        await self.audio.toggle_mute()

    async def _mic_mute(self, message):
        await self.audio.toggle_mic_mute()

    async def _apps(self, message):
        return {"t": "apps", "apps": self.apps.list()}

    async def _launch(self, message):
        await self._close_overview()
        await self.apps.launch(message.get("app"))

    async def _search(self, message):
        """Open GNOME's search; what is typed next goes into it."""
        if not await asyncio.to_thread(self.apps.overview_open):
            self.input.tap("super")
            await asyncio.sleep(OVERVIEW_DELAY)

    async def _web_search(self, message):
        query = message.get("query")
        if not isinstance(query, str) or not 0 < len(query.strip()) <= MAX_QUERY:
            raise ValueError("type something to search for")
        await self._close_overview()
        await self.apps.search_web(query.strip())

    async def _close_overview(self):
        # Otherwise the new window opens behind the overview.
        if await asyncio.to_thread(self.apps.overview_open):
            self.input.tap("super")

    async def _switcher(self, message):
        steps = {name: getattr(self.switcher, name)
                 for name in ("open", "next", "previous", "select", "cancel")}
        action = message.get("action")
        if not isinstance(action, str) or action not in steps:
            raise ValueError("unknown switcher action")
        steps[action]()

    async def _window(self, message):
        self.input.tap(*self.desktop.window_keys(message.get("action")))

    async def _brightness(self, message):
        level = _number(message, "level")
        await asyncio.to_thread(self.desktop.set_brightness, level)

    async def _power(self, message):
        action = message.get("action")
        await asyncio.to_thread(self.desktop.power, action)
        if action == "lock":
            self.guard.block()  # do not wait for the next reading

    async def _media(self, message):
        await asyncio.to_thread(self.media.command, message.get("player"), message.get("action"))

    async def _seek(self, message):
        position = _number(message, "position")
        await asyncio.to_thread(self.media.seek, message.get("player"), position)


def _number(message, key):
    value = message.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{key} must be a number")
    return value


def _step(message, key):
    return min(max(_number(message, key), -MAX_STEP), MAX_STEP)
