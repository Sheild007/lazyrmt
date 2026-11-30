import asyncio

import pytest
from aiohttp import WSMsgType, WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer
from evdev import ecodes as e

from lazyrmt.assets import Assets
from lazyrmt.auth import Auth
from lazyrmt.main import UNAUTHORIZED, create_app, host_allowed
from lazyrmt.remote import Remote
from tests.fakes import (
    FakeApps,
    FakeAudio,
    FakeDesktop,
    FakeGuard,
    FakeMedia,
    fake_input,
)

NAMES = frozenset({"localhost", "fedora", "fedora.local"})


@pytest.mark.parametrize(
    "host", ["192.168.8.101:8765", "localhost:8765", "Fedora.local:8765", "[fe80::1]:8765"]
)
def test_own_addresses_are_allowed(host):
    assert host_allowed(host, NAMES)


@pytest.mark.parametrize("host", ["evil.example:8765", "fedora.local.evil.example", "", "[bad"])
def test_foreign_host_names_are_refused(host):
    assert not host_allowed(host, NAMES)


class Rig:
    def __init__(self, tmp_path):
        self.virtual, self.log, self.pasted = fake_input()
        self.audio = FakeAudio()
        self.guard = FakeGuard()
        self.auth = Auth(tmp_path)
        self.media = FakeMedia()
        self.assets = Assets()
        self.apps = FakeApps([{"id": "files.desktop", "name": "Files", "icon": None}])
        self.desktop = FakeDesktop()
        self.remote = Remote(
            self.virtual,
            self.audio,
            self.guard,
            self.media,
            self.assets,
            self.apps,
            self.desktop,
        )

    async def __aenter__(self):
        self.client = TestClient(TestServer(create_app(self.remote, self.auth, "fedora")))
        await self.client.start_server()
        self.origin = {"Origin": f"http://127.0.0.1:{self.client.port}"}
        return self

    async def __aexit__(self, *_):
        await self.client.close()

    async def connect(self, token=None):
        token = token or self.auth.redeem(self.auth.start_pairing(), "test")
        ws = await self.client.ws_connect("/ws", headers=self.origin)
        await ws.send_json({"t": "auth", "token": token})
        return ws


@pytest.fixture
async def rig(tmp_path):
    async with Rig(tmp_path) as running:
        yield running


async def reply(ws, kind):
    while True:
        message = await ws.receive_json(timeout=3)
        if message["t"] == kind:
            return message


async def settle(ws):
    """Wait until everything sent so far has been handled."""
    await ws.send_json({"t": "marker"})
    await reply(ws, "error")


async def test_pairing_over_http(rig):
    code = rig.auth.start_pairing()
    response = await rig.client.post("/api/pair", json={"code": code}, headers=rig.origin)
    assert response.status == 200
    assert rig.auth.check((await response.json())["token"])


@pytest.mark.parametrize(
    "headers",
    [{}, {"Origin": "http://evil.example"}, {"Origin": "null"}],
)
async def test_pairing_refuses_other_origins(rig, headers):
    code = rig.auth.start_pairing()
    response = await rig.client.post("/api/pair", json={"code": code}, headers=headers)
    assert response.status == 403


async def test_foreign_host_header_is_refused(rig):
    response = await rig.client.get("/", headers={"Host": "evil.example"})
    assert response.status == 403


async def test_websocket_refuses_other_origins(rig):
    with pytest.raises(WSServerHandshakeError):
        await rig.client.ws_connect("/ws", headers={"Origin": "http://evil.example"})


async def test_unpaired_phone_can_do_nothing(rig):
    ws = await rig.connect(token="made-up")
    await ws.send_json({"t": "click"})
    message = await ws.receive(timeout=3)
    assert message.type == WSMsgType.CLOSE and message.data == UNAUTHORIZED
    assert rig.log == []


async def test_pointer_works_when_unlocked(rig):
    ws = await rig.connect()
    await ws.send_json({"t": "move", "dx": 3, "dy": 0})
    await settle(ws)
    assert ("mouse", e.EV_REL, e.REL_X, 3) in rig.log


async def test_locked_laptop_accepts_only_audio(rig):
    rig.guard.allowed = False
    ws = await rig.connect()
    for message in (
        {"t": "move", "dx": 3, "dy": 3},
        {"t": "click"},
        {"t": "key", "keys": ["enter"]},
        {"t": "text", "insert": "secret", "backspace": 2},
        {"t": "volume", "level": 0.2},
        {"t": "media", "player": "spotify", "action": "next"},
        {"t": "apps"},
        {"t": "launch", "app": "files.desktop"},
        {"t": "search"},
        {"t": "web_search", "query": "x"},
        {"t": "window", "action": "close"},
        {"t": "brightness", "level": 0.1},
        {"t": "power", "action": "shutdown"},
        {"t": "switcher", "action": "open"},
    ):
        await ws.send_json(message)
    await settle(ws)
    assert rig.log == [] and rig.pasted == []
    assert rig.audio.calls == [("volume", 0.2)]
    assert rig.media.calls == [("spotify", "next")]
    assert rig.apps.calls == [] and rig.desktop.calls == []


async def test_typing_stops_when_the_laptop_locks(rig):
    remaining = [4]

    def allowed():
        remaining[0] -= 1
        return remaining[0] >= 0

    rig.guard.input_allowed = allowed
    ws = await rig.connect()
    await ws.send_json({"t": "text", "insert": "abcdefgh"})
    await settle(ws)
    pressed = [code for _, kind, code, value in rig.log if kind == e.EV_KEY and value == 1]
    assert 0 < len(pressed) < 8


@pytest.mark.parametrize(
    "message",
    [
        {"t": "shell", "cmd": "id"},
        {"t": "move", "dx": "1", "dy": 0},
        {"t": "key", "keys": []},
        {"t": "text", "insert": "x" * 3000},
        {"t": "text", "backspace": -1},
        {"t": "button", "button": "nope", "down": True},
        [1, 2],
    ],
)
async def test_bad_messages_do_nothing(rig, message):
    ws = await rig.connect()
    await ws.send_json(message)
    assert (await reply(ws, "error"))["message"]
    assert rig.log == []


async def test_disconnect_releases_a_held_button(rig):
    ws = await rig.connect()
    await ws.send_json({"t": "button", "button": "left", "down": True})
    await settle(ws)
    await ws.close()
    await asyncio.sleep(0.1)
    assert rig.log[-1] == ("mouse", e.EV_KEY, e.BTN_LEFT, 0)


async def test_unpairing_closes_a_live_connection(rig):
    ws = await rig.connect()
    await reply(ws, "state")
    rig.auth.unpair_all()
    await ws.send_json({"t": "click"})
    while True:
        message = await ws.receive(timeout=3)
        if message.type != WSMsgType.TEXT:
            break
    assert message.data == UNAUTHORIZED
    assert rig.log == []


async def test_only_registered_images_can_be_downloaded(rig, tmp_path):
    picture, secret = tmp_path / "art", tmp_path / "secret"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n....")
    secret.write_text("password")
    response = await rig.client.get(rig.assets.url(picture))
    assert response.status == 200 and response.content_type == "image/png"
    assert (await rig.client.get(rig.assets.url(secret))).status == 404
    assert (await rig.client.get("/asset/made-up")).status == 404
    assert (await rig.client.get("/asset/..%2F..%2Fetc%2Fpasswd")).status == 404


async def test_app_list_is_sent_back(rig):
    ws = await rig.connect()
    await ws.send_json({"t": "apps"})
    assert (await reply(ws, "apps"))["apps"][0]["id"] == "files.desktop"


@pytest.mark.parametrize("overview, presses", [(False, 2), (True, 0)])
async def test_search_opens_the_overview_only_if_closed(rig, overview, presses):
    rig.apps.overview = overview
    ws = await rig.connect()
    await ws.send_json({"t": "search"})
    await settle(ws)
    assert len(rig.log) == presses


async def test_opening_something_closes_the_overview_first(rig):
    rig.apps.overview = True
    ws = await rig.connect()
    await ws.send_json({"t": "web_search", "query": "  weather  "})
    await settle(ws)
    assert [code for _, _, code, _ in rig.log] == [e.KEY_LEFTMETA] * 2
    assert rig.apps.calls == [("web", "weather")]


async def test_window_action_presses_the_shortcut(rig):
    ws = await rig.connect()
    await ws.send_json({"t": "window", "action": "close"})
    await settle(ws)
    assert [(code, value) for _, _, code, value in rig.log][:2] == [
        (e.KEY_LEFTALT, 1),
        (e.KEY_F4, 1),
    ]


async def test_locking_from_the_phone_blocks_input_at_once(rig):
    ws = await rig.connect()
    await ws.send_json({"t": "power", "action": "lock"})
    await ws.send_json({"t": "click"})
    await settle(ws)
    assert rig.desktop.calls == [("power", "lock")]
    assert rig.log == []


def keys_pressed(log):
    return [(code, value) for _, kind, code, value in log if kind == e.EV_KEY]


ALT_TAB = [(e.KEY_LEFTALT, 1), (e.KEY_TAB, 1), (e.KEY_TAB, 0)]
CANCEL = [(e.KEY_ESC, 1), (e.KEY_ESC, 0), (e.KEY_LEFTALT, 0)]


async def test_switcher_holds_alt_until_the_finger_lifts(rig):
    ws = await rig.connect()
    for action in ("open", "next", "select"):
        await ws.send_json({"t": "switcher", "action": action})
    await settle(ws)
    tab = [(e.KEY_TAB, 1), (e.KEY_TAB, 0)]
    assert keys_pressed(rig.log) == [*ALT_TAB, *tab, (e.KEY_LEFTALT, 0)]


async def test_disconnect_cancels_the_switcher_instead_of_switching(rig):
    ws = await rig.connect()
    await ws.send_json({"t": "switcher", "action": "open"})
    await settle(ws)
    await ws.close()
    await asyncio.sleep(0.1)
    assert keys_pressed(rig.log) == [*ALT_TAB, *CANCEL]


async def test_another_action_cancels_the_switcher_first(rig):
    ws = await rig.connect()
    await ws.send_json({"t": "switcher", "action": "open"})
    await ws.send_json({"t": "click"})
    await settle(ws)
    assert keys_pressed(rig.log) == [*ALT_TAB, *CANCEL, (e.BTN_LEFT, 1), (e.BTN_LEFT, 0)]


@pytest.mark.parametrize("action", ["quit", None, [], "_release"])
async def test_unknown_switcher_actions_press_nothing(rig, action):
    ws = await rig.connect()
    await ws.send_json({"t": "switcher", "action": action})
    assert (await reply(ws, "error"))["message"]
    assert rig.log == []
