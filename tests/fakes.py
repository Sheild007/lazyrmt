"""Stand-ins that record events, so tests never touch the real desktop."""

import contextlib

from lazyrmt.input import VirtualInput


class FakeDevice:
    def __init__(self, log, name):
        self.log = log
        self.name = name

    def write(self, kind, code, value):
        self.log.append((self.name, kind, code, value))

    def syn(self):
        pass

    def close(self):
        pass


def fake_input():
    log, pasted = [], []

    async def copy(text):
        pasted.append(text)

    virtual = VirtualInput(FakeDevice(log, "kbd"), FakeDevice(log, "mouse"), copy=copy)
    return virtual, log, pasted


class FakeAudio:
    def __init__(self):
        self.calls = []

    async def state(self):
        return {"volume": 0.5, "muted": False, "mic_muted": False}

    async def set_volume(self, level):
        self.calls.append(("volume", level))

    async def toggle_mute(self):
        self.calls.append(("mute",))

    async def toggle_mic_mute(self):
        self.calls.append(("mic_mute",))


class FakeMedia:
    def __init__(self, players=()):
        self.calls = []
        self.list = list(players)

    def players(self):
        return self.list

    def command(self, player, action):
        self.calls.append((player, action))

    def seek(self, player, position):
        self.calls.append((player, "seek", position))


class FakeApps:
    def __init__(self, apps=()):
        self.calls = []
        self.apps = list(apps)
        self.overview = False

    def list(self):
        return self.apps

    async def launch(self, app_id):
        self.calls.append(("launch", app_id))

    async def search_web(self, query):
        self.calls.append(("web", query))

    def overview_open(self):
        return self.overview


class FakeDesktop:
    def __init__(self):
        self.calls = []

    def window_keys(self, action):
        if action != "close":
            raise ValueError("unknown window action")
        return ["alt", "f4"]

    def switcher_keys(self):
        return ["alt"], "tab"

    def brightness(self):
        return 0.8

    def set_brightness(self, level):
        self.calls.append(("brightness", level))

    def power(self, action):
        self.calls.append(("power", action))


class FakeGuard:
    def __init__(self, allowed=True):
        self.allowed = allowed

    def input_allowed(self):
        return self.allowed

    def block(self):
        self.allowed = False

    def nudge(self):
        pass

    @contextlib.asynccontextmanager
    async def watching(self):
        yield

    async def run(self):
        pass
