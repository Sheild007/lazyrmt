import asyncio
import contextlib

import pytest
from aiohttp import WSMsgType, WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer

from lazyrmt.main import UNAUTHORIZED, create_app
from tests.test_server import Rig, reply, rig  # noqa: F401  (fixture)


class FakeSpeaker:
    def __init__(self):
        self.listening = []
        self.updates = []
        self.cleaned = self.closed = False

    async def clean_up(self):
        self.cleaned = True

    async def close(self):
        self.closed = True

    @contextlib.asynccontextmanager
    async def listen(self, mode):
        queue = asyncio.Queue()
        for frame in (b"\x01" * 8, b"\x02" * 8):
            queue.put_nowait(frame)
        self.listening.append(mode)
        try:
            yield queue
        finally:
            self.listening.remove(mode)

    async def update(self, queue, mode=None, lag_ms=None):
        self.updates.append((mode, lag_ms))


class SpeakerRig(Rig):
    def __init__(self, tmp_path, speaker):
        super().__init__(tmp_path)
        self.speaker = speaker

    async def __aenter__(self):
        app = create_app(self.remote, self.auth, "fedora", speaker=self.speaker)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.origin = {"Origin": f"http://127.0.0.1:{self.client.port}"}
        return self

    async def listen(self, mode="phone", token=None):
        token = token or self.auth.redeem(self.auth.start_pairing(), "test")
        ws = await self.client.ws_connect("/audio", headers=self.origin)
        await ws.send_json({"t": "listen", "token": token, "mode": mode})
        return ws


@pytest.fixture
async def speaker_rig(tmp_path):
    async with SpeakerRig(tmp_path, FakeSpeaker()) as running:
        yield running


async def test_a_paired_phone_receives_the_sound_frames(speaker_rig):
    ws = await speaker_rig.listen("both")
    assert (await ws.receive_bytes(timeout=3)) == b"\x01" * 8
    assert (await ws.receive_bytes(timeout=3)) == b"\x02" * 8
    assert speaker_rig.speaker.listening == ["both"]
    await ws.close()


async def test_the_phone_changes_mode_and_reports_its_lag(speaker_rig):
    ws = await speaker_rig.listen()
    await ws.send_json({"t": "mode", "mode": "both"})
    await ws.send_json({"t": "lag", "ms": 72.5})
    await ws.send_json({"t": "lag", "ms": "fast"})  # ignored
    await ws.send_json({"t": "lag", "ms": True})  # ignored
    await ws.send_str("not json")  # ignored
    for _ in range(50):
        if len(speaker_rig.speaker.updates) == 2:
            break
        await asyncio.sleep(0.02)
    assert speaker_rig.speaker.updates == [("both", None), (None, 72.5)]
    await ws.close()


async def test_closing_the_socket_stops_listening(speaker_rig):
    ws = await speaker_rig.listen()
    await ws.receive_bytes(timeout=3)
    await ws.close()
    for _ in range(50):
        if not speaker_rig.speaker.listening:
            break
        await asyncio.sleep(0.02)
    assert speaker_rig.speaker.listening == []


@pytest.mark.parametrize("token", ["wrong", None])
async def test_an_unpaired_phone_hears_nothing(speaker_rig, token):
    ws = await speaker_rig.client.ws_connect("/audio", headers=speaker_rig.origin)
    await ws.send_json({"t": "listen", "token": token, "mode": "phone"})
    message = await ws.receive(timeout=3)
    assert message.type == WSMsgType.CLOSE
    assert ws.close_code == UNAUTHORIZED
    assert speaker_rig.speaker.listening == []


async def test_another_website_cannot_listen(speaker_rig):
    with pytest.raises(WSServerHandshakeError):
        await speaker_rig.client.ws_connect("/audio", headers={"Origin": "http://evil.example"})


async def test_the_server_owns_the_speaker_lifecycle(tmp_path):
    speaker = FakeSpeaker()
    async with SpeakerRig(tmp_path, speaker):
        assert speaker.cleaned  # leftovers from a crash are removed at startup
    assert speaker.closed


async def test_without_a_speaker_the_phone_is_told_and_audio_is_absent(rig):
    ws = await rig.connect()
    state = await reply(ws, "state")
    assert state["speaker"] is False
    response = await rig.client.get("/audio", headers=rig.origin)
    assert response.status == 404


async def test_with_a_speaker_the_state_says_so(speaker_rig):
    ws = await speaker_rig.connect()
    assert (await reply(ws, "state"))["speaker"] is True
