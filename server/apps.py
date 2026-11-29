"""Installed applications, launching them, and searching."""

import asyncio
from urllib.parse import quote_plus

from . import bus

SEARCH_URL = "https://www.google.com/search?q="
# Icons are looked up at this size so they stay sharp on high density screens.
ICON_PIXELS = 128
LAUNCH_TIMEOUT = 10


def installed():
    """Return (id, name, icon file or None) for apps the app grid would show."""
    # Imported here: GTK needs a display, which tests do not have.
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, Gio, Gtk

    Gtk.init()
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    found = []
    for app in Gio.AppInfo.get_all():
        if not app.should_show():
            continue
        path = None
        icon = app.get_icon()
        if icon:
            file = theme.lookup_by_gicon(
                icon, ICON_PIXELS, 1, Gtk.TextDirection.NONE, Gtk.IconLookupFlags(0)
            ).get_file()
            path = file.get_path() if file else None
        found.append((app.get_id(), app.get_display_name(), path))
    return found


async def spawn_detached(*command):
    """Start a program that outlives the server.

    Anything started directly would belong to the server's systemd service and
    be killed when it restarts, so it gets a scope of its own.
    """
    process = await asyncio.create_subprocess_exec(
        "systemd-run", "--user", "--scope", "--quiet", "--collect", "--", *command,
        # A launched program inherits these; pipes would keep us waiting on it.
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        status = await asyncio.wait_for(process.wait(), LAUNCH_TIMEOUT)
    except asyncio.TimeoutError:
        return  # the program is running in the foreground, which is fine
    if status:
        raise OSError(f"could not start {command[0]}")


class Apps:
    def __init__(self, assets, installed=installed, spawn=spawn_detached):
        self._assets = assets
        self._installed = installed
        self._spawn = spawn

    def list(self):
        apps = [
            {"id": app_id, "name": name, "icon": self._assets.url(icon) if icon else None}
            for app_id, name, icon in self._installed()
        ]
        return sorted(apps, key=lambda app: app["name"].casefold())

    async def launch(self, app_id):
        if app_id not in {found for found, _, _ in self._installed()}:
            raise ValueError("that app is not installed")
        await self._spawn("gtk-launch", app_id)

    async def search_web(self, query):
        await self._spawn("xdg-open", SEARCH_URL + quote_plus(query))

    def overview_open(self):
        properties = bus.get_all(bus.SESSION, "org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell")
        return properties["OverviewActive"]
