import asyncio

import pytest

from lazyrmt import speaker
from lazyrmt.speaker import FRAME_BYTES, SINK, Routing, Speaker


class FakePactl:
    def __init__(self, default="speakers", modules="", sinks="1\tspeakers\tPipeWire\n"):
        self.calls = []
        self.default = default
        self.modules = modules
        self.sinks = sinks
        self._next = 100

    async def __call__(self, *args):
        self.calls.append(args)
        if args[0] == "load-module":
            self._next += 1
            return str(self._next)
        if args[0] == "get-default-sink":
            return self.default
        if args == ("list", "short", "modules"):
            return self.modules
        if args == ("list", "short", "sinks"):
            return self.sinks
        return ""

    def kinds(self):
        return [call[1] if call[0] == "load-module" else call[0] for call in self.calls]


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


async def test_phone_mode_moves_sound_to_a_virtual_output_only():
    pactl = FakePactl()
    await Routing(pactl).apply("phone", 90)
    assert pactl.kinds() == ["get-default-sink", "module-null-sink", "set-default-sink"]
    assert f"sink_name={SINK}" in pactl.calls[1]
    assert pactl.calls[2] == ("set-default-sink", SINK)


async def test_both_mode_delays_the_speakers_by_the_phone_lag():
    pactl = FakePactl()
    await Routing(pactl).apply("both", 87.6)
    loopback = pactl.calls[-1]
    assert loopback[1] == "module-loopback"
    assert f"source={SINK}.monitor" in loopback
    assert "sink=speakers" in loopback
    assert "latency_msec=88" in loopback


async def test_the_delay_follows_the_lag_only_when_it_moved_far_and_not_too_often():
    pactl, clock = FakePactl(), Clock()
    routing = Routing(pactl, clock)
    await routing.apply("both", 90)
    loads = lambda: sum(call[:2] == ("load-module", "module-loopback") for call in pactl.calls)
    clock.now = 30
    await routing.apply("both", 100)  # a small wobble
    assert loads() == 1
    clock.now = 31
    await routing.apply("both", 150)  # a real change
    assert loads() == 2
    clock.now = 35
    await routing.apply("both", 60)  # too soon after the last change
    assert loads() == 2


async def test_switching_to_phone_drops_the_speaker_copy():
    pactl = FakePactl()
    routing = Routing(pactl)
    await routing.apply("both", 90)
    await routing.apply("phone", 90)
    assert pactl.calls[-1] == ("unload-module", "102")


async def test_release_gives_the_sound_back_to_the_speakers():
    pactl = FakePactl()
    routing = Routing(pactl)
    await routing.apply("both", 90)
    pactl.calls.clear()
    await routing.release()
    assert pactl.calls == [
        ("unload-module", "102"),
        ("set-default-sink", "speakers"),
        ("unload-module", "101"),
    ]
    assert not routing.active
    await routing.release()  # nothing left to do
    assert len(pactl.calls) == 3


async def test_never_treats_its_own_output_as_the_speakers():
    pactl = FakePactl(default=SINK, sinks=f"5\t{SINK}\tPipeWire\n1\tspeakers\tPipeWire\n")
    await Routing(pactl).apply("both", 90)
    assert "sink=speakers" in pactl.calls[-1]


async def test_clean_up_removes_only_modules_left_by_an_earlier_run():
    pactl = FakePactl(modules=(
        "7\tmodule-null-sink\tsink_name=lazyrmt_phone sink_properties=x\n"
        "8\tmodule-loopback\tsource=lazyrmt_phone.monitor sink=speakers\n"
        "9\tmodule-null-sink\tsink_name=someone_else\n"
        "10\tmodule-always-sink\t\n"
    ))
    await Routing(pactl).clean_up()
    assert pactl.calls[1:] == [("unload-module", "7"), ("unload-module", "8")]


def frames_command(count):
    """A capture that produces `count` frames of silence, then ends."""
    return lambda: ("head", "-c", str(FRAME_BYTES * count), "/dev/zero")


async def test_listeners_share_one_capture_and_the_newest_mode_wins():
    pactl = FakePactl()
    phone = Speaker(Routing(pactl), command=lambda: ("cat", "/dev/zero"), grace=0)
    async with phone.listen("phone") as first, phone.listen("both") as second:
        assert len(await first.get()) == FRAME_BYTES
        assert len(await second.get()) == FRAME_BYTES
        assert pactl.kinds().count("module-null-sink") == 1
        assert pactl.kinds().count("module-loopback") == 1
    await asyncio.sleep(0.05)
    assert not phone.routing.active
    assert pactl.calls[-1] == ("unload-module", "101")


async def test_a_slow_phone_gets_recent_sound_not_a_backlog():
    phone = Speaker(Routing(FakePactl()), command=frames_command(50), grace=0)
    async with phone.listen("phone") as frames:
        await asyncio.sleep(0.3)  # the capture ends meanwhile
        assert frames.qsize() == speaker.QUEUE_FRAMES


async def test_a_quick_reconnect_keeps_the_sound_on_the_phone():
    pactl = FakePactl()
    phone = Speaker(Routing(pactl), command=lambda: ("cat", "/dev/zero"), grace=0.2)
    async with phone.listen("phone"):
        pass
    async with phone.listen("phone") as frames:
        await frames.get()
        assert pactl.kinds().count("module-null-sink") == 1
        assert "unload-module" not in pactl.kinds()
    await phone.close()
    assert not phone.routing.active


@pytest.mark.parametrize("mode", [None, "loud", 3])
async def test_an_unknown_mode_means_phone_only(mode):
    pactl = FakePactl()
    phone = Speaker(Routing(pactl), command=frames_command(1), grace=0)
    async with phone.listen(mode):
        assert "module-loopback" not in pactl.kinds()
    await phone.close()
