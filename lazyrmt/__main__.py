"""Command line: start the server, pair a phone, or forget all phones."""

import argparse
import logging
import shutil
import socket
import subprocess
import sys

from aiohttp import web

from . import __version__
from .apps import Apps
from .assets import Assets
from .audio import Audio
from .auth import CODE_TTL, Auth
from .desktop import Desktop
from .events import Changes
from .guard import BACKSTOP_INTERVAL, POLL_INTERVAL, LockGuard, SessionReader
from .input import VirtualInput
from .main import create_app
from .logos import Logos
from .media import Media
from .remote import Remote
from .speaker import Speaker

# Arbitrary unprivileged port; Fedora Workstation's firewall already allows it.
DEFAULT_PORT = 8765


def lan_address():
    """Return the address other devices on the local network can reach."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            # Connecting a UDP socket sends nothing; it only makes the kernel
            # choose the outgoing interface. The target is a documentation address.
            probe.connect(("192.0.2.1", 9))
        except OSError:
            return None
        return probe.getsockname()[0]


def urls(port):
    address = lan_address()
    found = [f"http://{address}:{port}"] if address else []
    return found + [f"http://{socket.gethostname().split('.')[0]}.local:{port}"]


def start(port):
    virtual_input = VirtualInput.create()
    session = SessionReader()
    changes = Changes(lambda: session.session_path)
    guard = LockGuard(
        session.is_locked,
        on_block=virtual_input.release_all,
        interval=lambda: BACKSTOP_INTERVAL if changes.signals_alive else POLL_INTERVAL,
    )
    assets = Assets()
    desktop = Desktop(lambda: session.session_path)
    remote = Remote(
        virtual_input, Audio(), guard, Media(assets, Logos(assets)), assets, Apps(assets), desktop, changes
    )
    app = create_app(remote, Auth(), speaker=Speaker())
    # Flushed so the address shows in the journal as soon as a service starts.
    print("Open on your phone:", *urls(port), sep="\n  ", flush=True)
    try:
        # No access log: it would record every request and bury real messages.
        web.run_app(app, port=port, print=None, access_log=None)
    finally:
        virtual_input.close()


def pair(port):
    code = Auth().start_pairing()
    address = urls(port)[0]
    if shutil.which("qrencode"):
        subprocess.run(["qrencode", "-t", "ansiutf8", address], check=False)
    print("Open on your phone:", *urls(port), sep="\n  ")
    print(f"\nPairing code: {code[:3]} {code[3:]}   (valid for {CODE_TTL // 60} minutes)")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="lazyrmt", description=__doc__)
    parser.add_argument("--version", action="version", version=f"lazyrmt {__version__}")
    parser.add_argument("command", choices=("start", "pair", "unpair"))
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    arguments = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if arguments.command == "start":
        start(arguments.port)
    elif arguments.command == "pair":
        pair(arguments.port)
    else:
        print(f"Removed {Auth().unpair_all()} paired device(s).")


if __name__ == "__main__":
    sys.exit(main())
