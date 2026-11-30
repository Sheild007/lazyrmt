"""Window shortcuts, screen brightness and power."""

import re
from pathlib import Path

from . import bus
from .input import KEYS

WM = "org.gnome.desktop.wm.keybindings"
MUTTER = "org.gnome.mutter.keybindings"

# action: (settings schema, key, keys to press if no shortcut is set)
WINDOW_ACTIONS = {
    "switch": (WM, "switch-applications", None),
    "close": (WM, "close", None),
    "minimize": (WM, "minimize", None),
    "maximize": (WM, "toggle-maximized", None),
    # GNOME leaves this unset; F11 is what most applications use themselves.
    "fullscreen": (WM, "toggle-fullscreen", ["f11"]),
    "tile_left": (MUTTER, "toggle-tiled-left", None),
    "tile_right": (MUTTER, "toggle-tiled-right", None),
    "workspace_left": (WM, "switch-to-workspace-left", None),
    "workspace_right": (WM, "switch-to-workspace-right", None),
    "workspace_up": (WM, "switch-to-workspace-up", None),
    "workspace_down": (WM, "switch-to-workspace-down", None),
}

_MODIFIERS = {"super": "super", "primary": "ctrl", "control": "ctrl", "ctrl": "ctrl",
              "shift": "shift", "alt": "alt"}
_NAMES = {"escape": "esc", "return": "enter", "page_up": "pageup", "page_down": "pagedown"}
_ACCELERATOR = re.compile(r"((?:<[A-Za-z]+>)*)([A-Za-z0-9_]+)")

LOGIN = "org.freedesktop.login1"
# Below this a laptop panel can look switched off, with no way to see how to
# turn it back up.
MIN_BRIGHTNESS = 0.05


def parse_accelerator(text):
    """Turn a GTK accelerator such as "<Shift><super>h" into key names.

    https://docs.gtk.org/gtk4/func.accelerator_parse.html
    Returns None for keys the virtual keyboard does not have.
    """
    match = _ACCELERATOR.fullmatch(text)
    if not match:
        return None
    modifiers = [_MODIFIERS.get(m.lower()) for m in re.findall(r"<(\w+)>", match[1])]
    key = _NAMES.get(match[2].lower(), match[2].lower())
    if None in modifiers or key not in KEYS:
        return None
    return [*modifiers, key]


def read_shortcuts(schema, key):
    from gi.repository import Gio

    # Gio aborts the whole process when asked for a schema that does not exist.
    found = Gio.SettingsSchemaSource.get_default().lookup(schema, True)
    if found is None or not found.has_key(key):
        return []
    return Gio.Settings.new(schema).get_strv(key)


class Desktop:
    def __init__(self, session_path, shortcuts=read_shortcuts,
                 backlights=Path("/sys/class/backlight")):
        self._session_path = session_path
        self._shortcuts = shortcuts
        self._backlights = backlights

    def window_keys(self, action):
        """Keys for a window action, read each time so changed shortcuts apply."""
        if action not in WINDOW_ACTIONS:
            raise ValueError("unknown window action")
        schema, key, fallback = WINDOW_ACTIONS[action]
        for accelerator in self._shortcuts(schema, key):
            keys = parse_accelerator(accelerator)
            if keys:
                return keys
        if fallback:
            return fallback
        raise ValueError(f"set a keyboard shortcut for “{key}” in GNOME Settings")

    def switcher_keys(self):
        """Return (modifiers to hold, key to tap) for the app switcher."""
        configured = self._shortcuts(WM, "switch-applications")
        # A shortcut without a modifier leaves nothing to hold down.
        usable = [keys for keys in map(parse_accelerator, configured) if keys and len(keys) > 1]
        if not usable:
            raise ValueError("set a keyboard shortcut for “switch-applications” in GNOME Settings")
        # Alt before Super when both are set: it is the familiar Alt+Tab, and a
        # Super key released on its own would open the overview.
        keys = next((k for k in usable if "alt" in k), usable[0])
        return keys[:-1], keys[-1]

    def _backlight(self):
        # Only built-in panels appear here; external monitors need DDC/CI.
        return next(iter(sorted(self._backlights.glob("*"))), None)

    def brightness(self):
        device = self._backlight()
        if device is None:
            return None
        current = int((device / "brightness").read_text())
        return current / int((device / "max_brightness").read_text())

    def set_brightness(self, level):
        device = self._backlight()
        if device is None:
            raise ValueError("this computer has no adjustable screen")
        level = min(max(level, MIN_BRIGHTNESS), 1.0)
        maximum = int((device / "max_brightness").read_text())
        # logind lets the session owner change brightness without root.
        bus.call(bus.SYSTEM, LOGIN, self._session_path(), f"{LOGIN}.Session",
                 "SetBrightness", "ssu", ("backlight", device.name, round(level * maximum)))

    def power(self, action):
        if action == "lock":
            bus.call(bus.SESSION, "org.gnome.ScreenSaver", "/org/gnome/ScreenSaver",
                     "org.gnome.ScreenSaver", "Lock")
        elif action == "sleep":
            try:
                bus.call(bus.SYSTEM, LOGIN, "/org/freedesktop/login1", f"{LOGIN}.Manager",
                         "Suspend", "b", (False,))
            except Exception as error:
                # logind asks for a password while any program blocks sleep.
                raise OSError(
                    "The laptop would not sleep. Something may be keeping it awake, "
                    "such as playing audio or video."
                ) from error
        elif action in ("restart", "shutdown"):
            # GNOME's session manager rather than logind: it shows a countdown
            # on the laptop and lists unsaved work instead of killing it.
            bus.call(bus.SESSION, "org.gnome.SessionManager", "/org/gnome/SessionManager",
                     "org.gnome.SessionManager", "Reboot" if action == "restart" else "Shutdown")
        else:
            raise ValueError("unknown power action")
