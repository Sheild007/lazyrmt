"""Media players, through the MPRIS D-Bus interface that most players and
browsers implement: https://specifications.freedesktop.org/mpris-spec/latest/
"""

import glob
import os
from urllib.parse import unquote, urlsplit

from . import bus

PREFIX = "org.mpris.MediaPlayer2."
OBJECT = "/org/mpris/MediaPlayer2"
ROOT = "org.mpris.MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"
COMMANDS = {"play_pause": "PlayPause", "next": "Next", "previous": "Previous"}
MICROSECONDS = 1_000_000


def host_file(path):
    """Find a file named by a player, which may be sandboxed.

    A Flatpak app such as Chrome reports paths in its private /tmp; on the host
    that directory is under the runtime directory.
    """
    if os.path.isfile(path):
        return path
    if not path.startswith("/tmp/") or ".." in path.split("/"):
        return None
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    inside = glob.escape(path.removeprefix("/tmp/"))
    matches = glob.glob(f"{glob.escape(runtime)}/.flatpak/*/tmp/{inside}")
    return matches[0] if matches else None


class Media:
    def __init__(self, assets):
        self._assets = assets

    def _names(self):
        (names,) = bus.call(
            bus.SESSION,
            "org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            "org.freedesktop.DBus",
            "ListNames",
        )
        return [name for name in names if name.startswith(PREFIX)]

    def players(self):
        """Describe every player, those that are playing first."""
        found = []
        for name in self._names():
            try:
                found.append(self._describe(name))
            except Exception:
                continue  # it quit, or does not answer
        return sorted(found, key=lambda p: (not p["playing"], p["name"]))

    def _describe(self, name):
        root = bus.get_all(bus.SESSION, name, OBJECT, ROOT)
        player = bus.get_all(bus.SESSION, name, OBJECT, PLAYER)
        data = player.get("Metadata", {})
        length = data.get("mpris:length", 0) / MICROSECONDS
        return {
            "id": name.removeprefix(PREFIX),
            "name": root.get("Identity", name.removeprefix(PREFIX)),
            "playing": player.get("PlaybackStatus") == "Playing",
            "title": str(data.get("xesam:title", "")),
            "artist": ", ".join(map(str, data.get("xesam:artist", []))),
            "art": self._art(data.get("mpris:artUrl", "")),
            "length": length,
            "position": player.get("Position", 0) / MICROSECONDS,
            "rate": player.get("Rate", 1.0),
            "can_seek": bool(player.get("CanSeek") and length and "mpris:trackid" in data),
            "can_next": bool(player.get("CanGoNext")),
            "can_previous": bool(player.get("CanGoPrevious")),
        }

    def _art(self, url):
        parts = urlsplit(str(url))
        if parts.scheme == "https":
            return str(url)
        if parts.scheme != "file":
            return None
        path = host_file(unquote(parts.path))
        return self._assets.url(path) if path else None

    def _checked_name(self, player_id):
        name = f"{PREFIX}{player_id}"
        if name not in self._names():
            raise ValueError("that player is gone")
        return name

    def command(self, player_id, action):
        if action not in COMMANDS:
            raise ValueError("unknown media action")
        name = self._checked_name(player_id)
        bus.call(bus.SESSION, name, OBJECT, PLAYER, COMMANDS[action])

    def seek(self, player_id, seconds):
        name = self._checked_name(player_id)
        track = bus.get_all(bus.SESSION, name, OBJECT, PLAYER)["Metadata"].get("mpris:trackid")
        if not track:
            raise ValueError("this player cannot seek")
        # SetPosition ignores requests for any track other than the current one,
        # which protects against seeking in the next song by mistake.
        bus.call(
            bus.SESSION,
            name,
            OBJECT,
            PLAYER,
            "SetPosition",
            "ox",
            (track, int(max(seconds, 0) * MICROSECONDS)),
        )
