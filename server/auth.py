"""Pairing codes and per-device tokens.

State lives in files because `./remote pair` runs as a separate process from
the server that receives the code.
"""

import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

# Long enough to walk to the phone and type six digits.
CODE_TTL = 120
# With five guesses against a million codes, guessing succeeds 1 time in 200000.
MAX_ATTEMPTS = 5


def default_directory():
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "phone-remote"


class Auth:
    def __init__(self, directory=None, clock=time.time):
        self._directory = Path(directory) if directory else default_directory()
        self._pairing = self._directory / "pairing.json"
        self._devices = self._directory / "devices.json"
        self._clock = clock

    def start_pairing(self):
        code = f"{secrets.randbelow(10**6):06d}"
        self._write(
            self._pairing,
            {"code": code, "expires": self._clock() + CODE_TTL, "attempts": MAX_ATTEMPTS},
        )
        return code

    def redeem(self, code, name):
        """Exchange the current pairing code for a new token, or return None."""
        pairing = self._read(self._pairing, None)
        if pairing is None:
            return None
        if self._clock() > pairing["expires"] or pairing["attempts"] <= 0:
            self._pairing.unlink(missing_ok=True)
            return None
        # Counted before comparing, so an interrupted request still costs a try.
        pairing["attempts"] -= 1
        self._write(self._pairing, pairing)
        if not isinstance(code, str) or not hmac.compare_digest(
            code.encode(), pairing["code"].encode()
        ):
            if pairing["attempts"] <= 0:
                self._pairing.unlink(missing_ok=True)
            return None
        self._pairing.unlink(missing_ok=True)
        token = secrets.token_urlsafe(32)
        devices = self.devices()
        devices.append(
            {"name": str(name)[:60], "token_hash": _digest(token), "paired": self._clock()}
        )
        self._write(self._devices, devices)
        return token

    def check(self, token):
        if not isinstance(token, str):
            return False
        digest = _digest(token)
        return any(hmac.compare_digest(digest, d["token_hash"]) for d in self.devices())

    def devices(self):
        return self._read(self._devices, [])

    def unpair_all(self):
        count = len(self.devices())
        self._devices.unlink(missing_ok=True)
        self._pairing.unlink(missing_ok=True)
        return count

    def _read(self, path, missing):
        try:
            return json.loads(path.read_text())
        except FileNotFoundError:
            return missing

    def _write(self, path, data):
        self._directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as handle:
            json.dump(data, handle)
        # Rename is atomic, so the other process never reads a half written file.
        os.replace(temporary, path)


def _digest(token):
    # A plain hash is enough: tokens are 256 random bits, not human passwords.
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()
