import stat

import pytest

from lazyrmt.auth import CODE_TTL, MAX_ATTEMPTS, Auth


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def auth(tmp_path, clock):
    return Auth(tmp_path / "state", clock=clock)


def wrong(code):
    return f"{(int(code) + 1) % 10**6:06d}"


def test_correct_code_gives_a_working_token(auth):
    token = auth.redeem(auth.start_pairing(), "iPhone")
    assert auth.check(token)
    assert not auth.check(token + "x")


def test_code_works_only_once(auth):
    code = auth.start_pairing()
    assert auth.redeem(code, "a")
    assert auth.redeem(code, "b") is None


def test_code_expires(auth, clock):
    code = auth.start_pairing()
    clock.now += CODE_TTL + 1
    assert auth.redeem(code, "late") is None


def test_code_is_destroyed_after_too_many_wrong_guesses(auth):
    code = auth.start_pairing()
    for _ in range(MAX_ATTEMPTS):
        assert auth.redeem(wrong(code), "guess") is None
    assert auth.redeem(code, "owner") is None


@pytest.mark.parametrize("bad", [None, 123456, "١٢٣٤٥٦", ""])
def test_malformed_codes_and_tokens_are_rejected(auth, bad):
    auth.start_pairing()
    assert auth.redeem(bad, "x") is None
    assert not auth.check(bad)


def test_nothing_is_accepted_without_pairing(auth):
    assert auth.redeem("000000", "x") is None
    assert not auth.check("anything")


def test_unpair_revokes_tokens(auth):
    token = auth.redeem(auth.start_pairing(), "a")
    assert auth.unpair_all() == 1
    assert not auth.check(token)


def test_state_is_private_and_holds_no_raw_token(auth, tmp_path):
    token = auth.redeem(auth.start_pairing(), "a")
    stored = tmp_path / "state" / "devices.json"
    assert stat.S_IMODE(stored.stat().st_mode) == 0o600
    assert stat.S_IMODE(stored.parent.stat().st_mode) == 0o700
    assert token not in stored.read_text()
