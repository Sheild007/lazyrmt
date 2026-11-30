import pytest

from lazyrmt import audio
from lazyrmt.audio import Audio, parse_volume


@pytest.mark.parametrize(
    "output, expected",
    [("Volume: 0.69\n", (0.69, False)), ("Volume: 0.00 [MUTED]\n", (0.0, True))],
)
def test_parse_volume(output, expected):
    assert parse_volume(output) == expected


def test_parse_volume_rejects_other_output():
    with pytest.raises(ValueError):
        parse_volume("Node not found")


@pytest.mark.parametrize("requested, applied", [(1.7, "1.00"), (-1, "0.00"), (0.5, "0.50")])
async def test_volume_is_clamped(monkeypatch, requested, applied):
    commands = []

    async def fake(*args):
        commands.append(args)
        return ""

    monkeypatch.setattr(audio, "_wpctl", fake)
    await Audio().set_volume(requested)
    assert commands[0] == ("set-volume", audio.SPEAKER, applied)
    assert (len(commands) == 2) == (applied != "0.00")
