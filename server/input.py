"""Virtual keyboard and mouse backed by the kernel's uinput interface.

uinput is used rather than Mutter's RemoteDesktop D-Bus API or ydotool: the
devices behave like real hardware under Wayland, python-evdev is enough to
drive them, and no extra daemon has to run.
"""

import asyncio

from evdev import UInput, ecodes as e

# One wheel notch in the kernel's high resolution scroll units.
# https://www.kernel.org/doc/html/latest/input/event-codes.html#ev-rel
WHEEL_NOTCH = 120

# Pause between typed characters. Writing a long string at full speed can
# overflow the compositor's evdev buffer, which silently drops keys. The value
# is arbitrary and still allows about 250 characters per second.
KEY_DELAY = 0.004

# Time given to the clipboard owner to start serving before the paste shortcut
# is pressed. Arbitrary; raise it if pastes arrive empty.
PASTE_SETTLE = 0.1

KEYS = {
    "esc": e.KEY_ESC,
    "tab": e.KEY_TAB,
    "enter": e.KEY_ENTER,
    "backspace": e.KEY_BACKSPACE,
    "delete": e.KEY_DELETE,
    "insert": e.KEY_INSERT,
    "space": e.KEY_SPACE,
    "up": e.KEY_UP,
    "down": e.KEY_DOWN,
    "left": e.KEY_LEFT,
    "right": e.KEY_RIGHT,
    "home": e.KEY_HOME,
    "end": e.KEY_END,
    "pageup": e.KEY_PAGEUP,
    "pagedown": e.KEY_PAGEDOWN,
    "print": e.KEY_SYSRQ,
    "ctrl": e.KEY_LEFTCTRL,
    "shift": e.KEY_LEFTSHIFT,
    "alt": e.KEY_LEFTALT,
    "super": e.KEY_LEFTMETA,
}
KEYS.update({f"f{n}": getattr(e, f"KEY_F{n}") for n in range(1, 13)})
KEYS.update(
    {c: getattr(e, f"KEY_{c.upper()}") for c in "abcdefghijklmnopqrstuvwxyz0123456789"}
)

BUTTONS = {"left": e.BTN_LEFT, "right": e.BTN_RIGHT, "middle": e.BTN_MIDDLE}


def _us_layout():
    """Map each character a US keyboard can type to (keycode, needs_shift).

    Keycodes name physical keys, so this table is only correct while the
    desktop uses the "us" layout.
    """
    table = {" ": (e.KEY_SPACE, False), "\n": (e.KEY_ENTER, False), "\t": (e.KEY_TAB, False)}
    for c in "abcdefghijklmnopqrstuvwxyz":
        table[c] = (KEYS[c], False)
        table[c.upper()] = (KEYS[c], True)
    for plain, shifted in zip("1234567890", "!@#$%^&*()"):
        table[plain] = (KEYS[plain], False)
        table[shifted] = (KEYS[plain], True)
    for plain, shifted, code in (
        ("-", "_", e.KEY_MINUS),
        ("=", "+", e.KEY_EQUAL),
        ("[", "{", e.KEY_LEFTBRACE),
        ("]", "}", e.KEY_RIGHTBRACE),
        ("\\", "|", e.KEY_BACKSLASH),
        (";", ":", e.KEY_SEMICOLON),
        ("'", '"', e.KEY_APOSTROPHE),
        ("`", "~", e.KEY_GRAVE),
        (",", "<", e.KEY_COMMA),
        (".", ">", e.KEY_DOT),
        ("/", "?", e.KEY_SLASH),
    ):
        table[plain] = (code, False)
        table[shifted] = (code, True)
    return table


CHARS = _us_layout()


async def copy_to_clipboard(text):
    """Put text on both the clipboard and the primary selection.

    Both are set because applications disagree on which one Shift+Insert reads.
    """
    for extra in ((), ("--primary",)):
        process = await asyncio.create_subprocess_exec(
            "wl-copy",
            *extra,
            stdin=asyncio.subprocess.PIPE,
            # wl-copy forks a child that keeps serving the selection. If it
            # inherited a pipe, communicate() would never return.
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await process.communicate(text.encode())
        if process.returncode:
            raise OSError(f"wl-copy exited with status {process.returncode}")


class VirtualInput:
    def __init__(self, keyboard, mouse, copy=copy_to_clipboard):
        self._keyboard = keyboard
        self._mouse = mouse
        self._copy = copy
        self._held = []  # (device, keycode), oldest first
        self._remainder = {}

    @classmethod
    def create(cls):
        # Two devices because libinput classifies a device as one kind of
        # hardware; a keyboard and a mouse each get the expected handling.
        codes = {code for code, _ in CHARS.values()} | set(KEYS.values())
        keyboard = UInput({e.EV_KEY: sorted(codes)}, name="Phone Remote Keyboard")
        mouse = UInput(
            {
                e.EV_KEY: sorted(BUTTONS.values()),
                e.EV_REL: [
                    e.REL_X,
                    e.REL_Y,
                    e.REL_WHEEL,
                    e.REL_HWHEEL,
                    e.REL_WHEEL_HI_RES,
                    e.REL_HWHEEL_HI_RES,
                ],
            },
            name="Phone Remote Mouse",
        )
        return cls(keyboard, mouse)

    def close(self):
        self.release_all()
        self._keyboard.close()
        self._mouse.close()

    # --- mouse ---

    def _whole(self, axis, value):
        """Return the integer part of value, carrying the fraction forward.

        Slow finger movements produce deltas below one unit; truncating each
        one separately would make the pointer not move at all.
        """
        total = self._remainder.get(axis, 0.0) + value
        whole = int(total)
        self._remainder[axis] = total - whole
        return whole

    def move(self, dx, dy):
        for axis, value in ((e.REL_X, dx), (e.REL_Y, dy)):
            step = self._whole(axis, value)
            if step:
                self._mouse.write(e.EV_REL, axis, step)
        self._mouse.syn()

    def scroll(self, dx, dy):
        """Scroll by high resolution units; positive means right and up."""
        for fine, coarse, value in (
            (e.REL_HWHEEL_HI_RES, e.REL_HWHEEL, dx),
            (e.REL_WHEEL_HI_RES, e.REL_WHEEL, dy),
        ):
            step = self._whole(fine, value)
            if not step:
                continue
            self._mouse.write(e.EV_REL, fine, step)
            # The kernel contract is to send the legacy notch event too, for
            # programs that ignore the high resolution axis.
            notches = self._whole(coarse, step / WHEEL_NOTCH)
            if notches:
                self._mouse.write(e.EV_REL, coarse, notches)
        self._mouse.syn()

    def button(self, name, down):
        self._set(self._mouse, _lookup(BUTTONS, name), down)

    def click(self, name="left"):
        self.button(name, True)
        self.button(name, False)

    # --- keyboard ---

    def key(self, name, down):
        self._set(self._keyboard, _lookup(KEYS, name), down)

    def is_held(self, name):
        return (self._keyboard, _lookup(KEYS, name)) in self._held

    def tap(self, *names):
        """Press the keys in order, then release them in reverse order."""
        # Resolve every name first so a bad one cannot leave a modifier held.
        codes = [_lookup(KEYS, name) for name in names]
        self._chord(codes)

    async def press_slowly(self, name):
        """Tap a key and pause, for use in loops (see KEY_DELAY)."""
        self.tap(name)
        await asyncio.sleep(KEY_DELAY)

    def _chord(self, codes):
        for code in codes:
            self._set(self._keyboard, code, True)
        for code in reversed(codes):
            self._set(self._keyboard, code, False)

    async def type_text(self, text, still_allowed=lambda: True):
        """Type text, stopping as soon as still_allowed() turns false.

        Typing takes time, and the laptop may be locked halfway through.
        """
        if all(char in CHARS for char in text):
            for char in text:
                if not still_allowed():
                    return
                code, shift = CHARS[char]
                self._chord([e.KEY_LEFTSHIFT, code] if shift else [code])
                await asyncio.sleep(KEY_DELAY)
            return
        # Emoji and non-Latin scripts have no key on this layout, and GNOME
        # offers no way to inject arbitrary characters, so they are pasted.
        # Shift+Insert, unlike Ctrl+V, also works in terminals.
        await self._copy(text)
        await asyncio.sleep(PASTE_SETTLE)
        if still_allowed():
            self.tap("shift", "insert")

    # --- state ---

    def _set(self, device, code, down):
        device.write(e.EV_KEY, code, 1 if down else 0)
        device.syn()
        entry = (device, code)
        if down and entry not in self._held:
            self._held.append(entry)
        elif not down and entry in self._held:
            self._held.remove(entry)

    def release_all(self):
        """Let go of everything still held, e.g. after a phone disconnects."""
        for device, code in reversed(list(self._held)):
            self._set(device, code, False)


def _lookup(table, name):
    try:
        return table[name]
    except (KeyError, TypeError):
        raise ValueError(f"unknown key or button: {name!r}") from None
