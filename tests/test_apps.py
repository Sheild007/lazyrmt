import pytest

from lazyrmt.apps import Apps
from lazyrmt.assets import Assets


def make(spawned):
    async def spawn(*command):
        spawned.append(command)

    found = [("z.desktop", "zebra", None), ("a.desktop", "Apple", "/icons/apple.png")]
    return Apps(Assets(), installed=lambda: found, spawn=spawn)


def test_apps_are_sorted_by_name_and_icons_become_links():
    apple, zebra = make([]).list()
    assert apple["name"] == "Apple" and apple["icon"].startswith("/asset/")
    assert zebra["icon"] is None


async def test_only_listed_apps_can_be_launched():
    spawned = []
    apps = make(spawned)
    await apps.launch("a.desktop")
    for bad in ("rm", "../a.desktop", "--help", None):
        with pytest.raises(ValueError):
            await apps.launch(bad)
    assert spawned == [("gtk-launch", "a.desktop")]


async def test_web_search_is_encoded_into_one_argument():
    spawned = []
    await make(spawned).search_web("a b & c=d; rm -rf")
    assert spawned == [("xdg-open", "https://www.google.com/search?q=a+b+%26+c%3Dd%3B+rm+-rf")]
