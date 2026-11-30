import pytest

from lazyrmt import bus
from lazyrmt.desktop import MIN_BRIGHTNESS, Desktop, parse_accelerator


@pytest.mark.parametrize(
    "text, keys",
    [
        ("<Alt>F4", ["alt", "f4"]),
        ("<Shift><super>h", ["shift", "super", "h"]),
        ("<Super><Shift>Page_Up", ["super", "shift", "pageup"]),
        ("<Primary>Escape", ["ctrl", "esc"]),
        ("Print", ["print"]),
        ("<Super>comma", None),
        ("<Hyper>a", None),
        ("<Super>", None),
        ("", None),
    ],
)
def test_parse_accelerator(text, keys):
    assert parse_accelerator(text) == keys


def desktop_with(shortcuts, tmp_path=None):
    return Desktop(lambda: "/session/1", shortcuts=lambda _s, key: shortcuts.get(key, []),
                   **({"backlights": tmp_path} if tmp_path else {}))


def test_the_users_own_shortcut_is_used():
    desktop = desktop_with({"switch-to-workspace-left": ["<Super>comma", "<super>h"]})
    assert desktop.window_keys("workspace_left") == ["super", "h"]


def test_unset_shortcuts_fall_back_or_explain():
    desktop = desktop_with({})
    assert desktop.window_keys("fullscreen") == ["f11"]
    with pytest.raises(ValueError, match="GNOME Settings"):
        desktop.window_keys("close")
    with pytest.raises(ValueError):
        desktop.window_keys("format_disk")


@pytest.mark.parametrize(
    "configured, expected",
    [
        (["<Super>Tab", "<Alt>Tab"], (["alt"], "tab")),
        (["<Super>Tab"], (["super"], "tab")),
        (["Print", "<Primary><Super>Tab"], (["ctrl", "super"], "tab")),
    ],
)
def test_switcher_prefers_alt_and_needs_a_modifier(configured, expected):
    assert desktop_with({"switch-applications": configured}).switcher_keys() == expected


@pytest.mark.parametrize("configured", [[], ["Print"]])
def test_switcher_without_a_usable_shortcut_explains(configured):
    with pytest.raises(ValueError, match="GNOME Settings"):
        desktop_with({"switch-applications": configured}).switcher_keys()


@pytest.fixture
def calls(monkeypatch):
    made = []
    monkeypatch.setattr(bus, "call", lambda *args: made.append(args) or ())
    return made


def test_brightness_never_goes_dark(tmp_path, calls):
    panel = tmp_path / "panel"
    panel.mkdir()
    (panel / "max_brightness").write_text("1000\n")
    (panel / "brightness").write_text("250\n")
    desktop = desktop_with({}, tmp_path)
    assert desktop.brightness() == 0.25
    desktop.set_brightness(0)
    desktop.set_brightness(7)
    values = [call[-1][2] for call in calls]
    assert values == [round(MIN_BRIGHTNESS * 1000), 1000]


def test_no_backlight(tmp_path, calls):
    desktop = desktop_with({}, tmp_path)
    assert desktop.brightness() is None
    with pytest.raises(ValueError):
        desktop.set_brightness(0.5)
    assert calls == []


@pytest.mark.parametrize(
    "action, method", [("lock", "Lock"), ("restart", "Reboot"), ("shutdown", "Shutdown")]
)
def test_power_actions(calls, action, method):
    desktop_with({}).power(action)
    assert calls[0][4] == method


def test_blocked_sleep_is_explained(monkeypatch):
    def refuse(*_):
        raise RuntimeError("InteractiveAuthorizationRequired")

    monkeypatch.setattr(bus, "call", refuse)
    with pytest.raises(OSError, match="keeping it awake"):
        desktop_with({}).power("sleep")


def test_unknown_power_action(calls):
    with pytest.raises(ValueError):
        desktop_with({}).power("halt")
    assert calls == []
