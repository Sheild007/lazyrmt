from evdev import ecodes as e

from lazyrmt.switcher import AppSwitcher
from tests.fakes import FakeDesktop, fake_input


def make():
    virtual, log, _ = fake_input()
    return AppSwitcher(virtual, FakeDesktop()), virtual, log


def pressed(log):
    return [(code, value) for _, kind, code, value in log if kind == e.EV_KEY]


def test_open_holds_alt_and_selects_the_previous_app():
    switcher, _, log = make()
    switcher.open()
    assert switcher.is_open
    assert pressed(log) == [(e.KEY_LEFTALT, 1), (e.KEY_TAB, 1), (e.KEY_TAB, 0)]


def test_opening_twice_does_not_move_the_selection():
    switcher, _, log = make()
    switcher.open()
    log.clear()
    switcher.open()
    assert log == []


def test_previous_goes_back_with_shift():
    switcher, _, log = make()
    switcher.open()
    log.clear()
    switcher.previous()
    assert pressed(log) == [
        (e.KEY_LEFTSHIFT, 1),
        (e.KEY_TAB, 1),
        (e.KEY_TAB, 0),
        (e.KEY_LEFTSHIFT, 0),
    ]
    assert switcher.is_open


def test_select_releases_alt():
    switcher, _, log = make()
    switcher.open()
    log.clear()
    switcher.select()
    assert pressed(log) == [(e.KEY_LEFTALT, 0)]
    assert not switcher.is_open


def test_cancel_presses_escape_before_letting_go():
    switcher, _, log = make()
    switcher.open()
    log.clear()
    switcher.cancel()
    assert pressed(log) == [(e.KEY_ESC, 1), (e.KEY_ESC, 0), (e.KEY_LEFTALT, 0)]


def test_late_messages_after_closing_press_nothing():
    switcher, _, log = make()
    for step in (switcher.next, switcher.previous, switcher.select, switcher.cancel):
        step()
    assert log == []


def test_releasing_everything_elsewhere_closes_it():
    switcher, virtual, log = make()
    switcher.open()
    virtual.release_all()  # what the lock guard does
    assert not switcher.is_open
    log.clear()
    switcher.next()
    assert log == []
    switcher.open()
    assert switcher.is_open
