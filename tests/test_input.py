import re
from pathlib import Path

import pytest
from evdev import ecodes as e

from lazyrmt.input import KEYS
from tests.fakes import fake_input


def rel(log, code):
    return [value for _, kind, c, value in log if kind == e.EV_REL and c == code]


def keys(log):
    return [(code, value) for _, kind, code, value in log if kind == e.EV_KEY]


def test_slow_movement_accumulates_instead_of_being_lost():
    virtual, log, _ = fake_input()
    for _ in range(5):
        virtual.move(0.4, 0)
    assert sum(rel(log, e.REL_X)) == 2


def test_scroll_sends_one_legacy_notch_per_120_fine_units():
    virtual, log, _ = fake_input()
    for _ in range(4):
        virtual.scroll(0, -60)
    assert sum(rel(log, e.REL_WHEEL_HI_RES)) == -240
    assert rel(log, e.REL_WHEEL) == [-1, -1]


def test_tap_releases_in_reverse_order():
    virtual, log, _ = fake_input()
    virtual.tap("ctrl", "c")
    assert keys(log) == [
        (e.KEY_LEFTCTRL, 1),
        (e.KEY_C, 1),
        (e.KEY_C, 0),
        (e.KEY_LEFTCTRL, 0),
    ]


def test_tap_with_unknown_key_presses_nothing():
    virtual, log, _ = fake_input()
    with pytest.raises(ValueError):
        virtual.tap("ctrl", "nope")
    assert log == []


async def test_typing_uses_shift_for_capitals():
    virtual, log, pasted = fake_input()
    await virtual.type_text("A")
    assert keys(log) == [
        (e.KEY_LEFTSHIFT, 1),
        (e.KEY_A, 1),
        (e.KEY_A, 0),
        (e.KEY_LEFTSHIFT, 0),
    ]
    assert pasted == []


@pytest.mark.parametrize("text", ["سلام", "ok 👍"])
async def test_text_outside_the_layout_is_pasted_whole(text):
    virtual, log, pasted = fake_input()
    await virtual.type_text(text)
    assert pasted == [text]
    assert keys(log) == [
        (e.KEY_LEFTSHIFT, 1),
        (e.KEY_INSERT, 1),
        (e.KEY_INSERT, 0),
        (e.KEY_LEFTSHIFT, 0),
    ]


def test_release_all_lets_go_of_held_keys_and_buttons():
    virtual, log, _ = fake_input()
    virtual.key("super", True)
    virtual.button("left", True)
    log.clear()
    virtual.release_all()
    assert keys(log) == [(e.BTN_LEFT, 0), (e.KEY_LEFTMETA, 0)]
    log.clear()
    virtual.release_all()
    assert log == []


def test_every_key_button_in_the_web_app_names_a_real_key():
    page = (Path(__file__).parent.parent / "lazyrmt" / "web" / "index.html").read_text()
    names = set(re.findall(r'data-(?:key|mod)="([^"]+)"', page))
    assert {"left", "space", "right", "f"} <= names
    assert names <= set(KEYS)
