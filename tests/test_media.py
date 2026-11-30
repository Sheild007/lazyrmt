from concurrent.futures import ThreadPoolExecutor

import pytest

from lazyrmt import bus, media
from lazyrmt.assets import Assets, image_type
from lazyrmt.media import Media, host_file

SPOTIFY = media.PREFIX + "spotify"
CHROME = media.PREFIX + "chromium.instance2"


@pytest.fixture
def fake_bus(monkeypatch):
    calls = []
    players = {
        SPOTIFY: {
            "PlaybackStatus": "Paused",
            "Position": 5_000_000,
            "CanSeek": True,
            "CanGoNext": True,
            "CanGoPrevious": True,
            "Metadata": {
                "xesam:title": "Song",
                "xesam:artist": ["A", "B"],
                "mpris:length": 200_000_000,
                "mpris:trackid": "/track/1",
                "mpris:artUrl": "https://example.com/art.jpg",
            },
        },
        CHROME: {"PlaybackStatus": "Playing", "Metadata": {"mpris:artUrl": "http://insecure/x"}},
    }

    def call(_bus, name, path, interface, method, *args):
        if method == "ListNames":
            return (["org.freedesktop.DBus", *players],)
        calls.append((name, method, *args))
        return ()

    def get_all(_bus, name, path, interface):
        return {"Identity": name.rsplit(".", 1)[-1]} if interface == media.ROOT else players[name]

    monkeypatch.setattr(bus, "call", call)
    monkeypatch.setattr(bus, "get_all", get_all)
    return calls


def test_playing_players_come_first_and_times_are_in_seconds(fake_bus):
    chrome, spotify = Media(Assets()).players()
    assert chrome["id"] == "chromium.instance2" and chrome["playing"]
    assert chrome["art"] is None and not chrome["can_seek"]
    assert spotify["artist"] == "A, B"
    assert (spotify["position"], spotify["length"], spotify["can_seek"]) == (5, 200, True)
    assert spotify["art"] == "https://example.com/art.jpg"


def test_commands_go_to_the_chosen_player(fake_bus):
    Media(Assets()).command("spotify", "next")
    Media(Assets()).seek("spotify", 12.5)
    assert fake_bus == [
        (SPOTIFY, "Next"),
        (SPOTIFY, "SetPosition", "ox", ("/track/1", 12_500_000)),
    ]


@pytest.mark.parametrize("player, action", [("gone", "next"), ("spotify", "Quit")])
def test_unknown_players_and_actions_are_refused(fake_bus, player, action):
    with pytest.raises(ValueError):
        Media(Assets()).command(player, action)
    assert fake_bus == []


def test_sandboxed_cover_art_is_found(monkeypatch, tmp_path):
    inside = tmp_path / ".flatpak" / "com.example.App" / "tmp"
    inside.mkdir(parents=True)
    (inside / "art-[1]").write_bytes(b"x")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert host_file("/tmp/art-[1]") == str(inside / "art-[1]")
    assert host_file("/tmp/../etc/nothing-here") is None
    assert host_file("/home/nobody/missing") is None


def test_old_assets_are_forgotten():
    assets = Assets(limit=2)
    first = assets.url("/a")
    assets.url("/b")
    assert assets.url("/a") == first  # stable, and now the most recent
    assets.url("/c")
    assert assets.path(first.rsplit("/", 1)[1]) == "/a"
    assert len({assets.url("/a"), assets.url("/c")}) == 2


@pytest.mark.parametrize(
    "data, kind",
    [
        (b"\xff\xd8\xff\xe0", "image/jpeg"),
        (b"RIFF0000WEBPVP8 ", "image/webp"),
        (b'<?xml version="1.0"?>\n<!-- icon -->\n<svg/>', "image/svg+xml"),
        (b"<html></html>", None),
        (b"hello <svg>", None),
    ],
)
def test_image_type(data, kind):
    assert image_type(data) == kind


def test_assets_stay_consistent_across_threads():
    assets = Assets(limit=5)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda n: assets.url(f"/{n % 12}"), range(4000)))
    assert len(assets._names) == len(assets._paths) == 5
    assert all(assets.path(name) == path for path, name in assets._names.items())
