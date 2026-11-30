"""The state sent to the phone, with change notifications working."""

import pytest

from lazyrmt.assets import Assets
from lazyrmt.events import NoChanges
from lazyrmt.remote import Remote
from tests.fakes import (
    FakeApps,
    FakeAudio,
    FakeDesktop,
    FakeGuard,
    FakeMedia,
    fake_input,
)


class CountingAudio(FakeAudio):
    reads = 0

    async def state(self):
        self.reads += 1
        return await super().state()


class Working(NoChanges):
    audio_alive = signals_alive = True

    def connect(self, on_audio, on_media, on_lock):
        self.audio, self.media, self.lock = on_audio, on_media, on_lock


class RecordingGuard(FakeGuard):
    nudges = 0

    def nudge(self):
        self.nudges += 1


def make(changes):
    audio = CountingAudio()
    media = FakeMedia(
        [{"id": "a", "playing": True, "position": 1.0, "length": 90.0, "rate": 1.0}]
    )
    remote = Remote(
        fake_input()[0], audio, RecordingGuard(), media, Assets(), FakeApps(), FakeDesktop(), changes
    )
    return remote, audio


async def test_volume_is_read_only_after_a_change():
    changes = Working()
    remote, audio = make(changes)
    for _ in range(3):
        await remote.state()
    assert audio.reads == 1
    changes.audio()
    await remote.state()
    assert audio.reads == 2


@pytest.mark.parametrize("message", [{"t": "mute"}, {"t": "volume", "level": 0.2}])
async def test_our_own_volume_changes_show_at_once(message):
    remote, audio = make(Working())
    await remote.state()
    await remote.handle(message)
    await remote.state()
    assert audio.reads == 2


async def test_playing_position_advances_between_reads():
    remote, _ = make(Working())
    first = (await remote.state())["media"][0]["position"]
    remote._players.read_at -= 3
    assert (await remote.state())["media"][0]["position"] == pytest.approx(first + 3, abs=0.2)


async def test_without_watchers_everything_is_read_each_time():
    remote, audio = make(None)
    await remote.state()
    await remote.state()
    assert audio.reads == 2


async def test_the_screen_shield_blocks_before_anything_is_read():
    changes = Working()
    remote, _ = make(changes)
    changes.lock(True)
    assert not remote.guard.input_allowed()
    remote.guard.allowed = True
    changes.lock(False)
    changes.lock(None)
    assert remote.guard.input_allowed() and remote.guard.nudges == 2
