import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from lazyrmt import bus, media
from lazyrmt.assets import Assets, image_type
from lazyrmt.logos import Logos, icon_candidates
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


@pytest.mark.parametrize(
    "player, data, site",
    [
        ("chromium.instance2", {"xesam:title": "Netflix"}, "https://www.netflix.com/"),
        ("firefox.instance9", {"xesam:url": "https://www.youtube.com/watch?v=x"}, "https://www.youtube.com/"),
        ("chromium.instance2", {"xesam:title": "Some documentary"}, None),
        # A native player is not a browser, whatever its song is called.
        ("spotify", {"xesam:title": "Netflix"}, None),
    ],
)
def test_site_is_guessed_for_browsers_only(player, data, site):
    assert media.detect_site(player, data) == site


PAGE = """<link rel="icon" sizes="32x32" href="/small.png">
<link href='/touch.png' rel='apple-touch-icon' sizes='180x180'>"""


def test_touch_icon_is_preferred_over_favicon():
    assert icon_candidates(PAGE, "https://x.test/") == [
        "https://x.test/touch.png",
        "https://x.test/small.png",
        "https://x.test/favicon.ico",
    ]


def test_logo_is_fetched_in_the_background_then_served_from_cache(tmp_path):
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
    pages = {"https://x.test/": PAGE.encode(), "https://x.test/touch.png": png}
    done = threading.Event()

    def fetch(url, limit):
        try:
            return pages[url]
        finally:
            done.set()

    logos = Logos(Assets(), tmp_path, fetch)
    assert logos.get("https://x.test/") is None  # never waits for the network
    deadline = time.monotonic() + 5
    while not (tmp_path / "x.test").is_file() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert logos.get("https://x.test/").startswith("/asset/")


def test_failed_fetch_is_not_retried_every_poll(tmp_path):
    calls = []

    def fetch(url, limit):
        calls.append(url)
        raise OSError("offline")

    logos = Logos(Assets(), tmp_path, fetch)
    for _ in range(3):
        assert logos.get("https://x.test/") is None
        time.sleep(0.05)
    assert calls == ["https://x.test/"]


class FakeLogos:
    def get(self, home):
        return "/asset/logo"


def play(title, art):
    data = {"xesam:title": title, "mpris:artUrl": art}
    return Media(Assets(), FakeLogos())._cover("chromium.instance2", data)


def test_site_icon_beats_the_browsers_own_logo_when_the_title_is_the_site_name():
    # Chrome sends its own logo as art for a page that has none.
    assert play("Netflix", "https://chrome.test/logo.png") == "/asset/logo"


def test_real_cover_art_is_kept_for_pages_with_their_own_title():
    assert play("A video", "https://img.test/thumb.jpg") == "https://img.test/thumb.jpg"
    # With no art at all, the site icon still fills the gap.
    assert play("Netflix documentary", "") == "/asset/logo"
    assert play("Unrelated video", "") is None
