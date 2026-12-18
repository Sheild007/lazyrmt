#!/bin/sh
# Run as root in a clean, disposable container with the project at /src:
# installs the built package, runs the tests against exactly the libraries the
# package pulled in, checks what was installed, then removes it.
set -eu
src=${1:-/src}

if command -v dnf >/dev/null; then
  dnf -yq install "$src/dist/lazyrmt.noarch.rpm" >/dev/null
  dnf -yq install git dbus-daemon >/dev/null # for the tests only
  remove() { dnf -yq remove lazyrmt >/dev/null; }
else
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -yqq --no-install-recommends "$src/dist/lazyrmt_all.deb" >/dev/null
  apt-get install -yqq --no-install-recommends ca-certificates git dbus-daemon python3-venv >/dev/null
  remove() { apt-get remove -yqq lazyrmt >/dev/null; }
fi
. /etc/os-release
echo "== $PRETTY_NAME, $(/usr/bin/python3 --version), aiohttp $(/usr/bin/python3 -c 'import aiohttp; print(aiohttp.__version__)')"

lazyrmt --version
lazyrmt pair | grep -q "Pairing code" && echo "pair: ok"
/usr/bin/python3 -I -B -c '
import sys; sys.path.insert(0, "/usr/share/lazyrmt")
import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gtk
import importlib, pathlib
for name in sorted(p.stem for p in pathlib.Path("/usr/share/lazyrmt/lazyrmt").glob("*.py")):
    importlib.import_module("lazyrmt" if name == "__init__" else "lazyrmt." + name)
from lazyrmt.main import WEB
assert (WEB / "index.html").is_file() and (WEB / "icons" / "icon-192.png").is_file()
print("modules, GTK and web files: ok")'
for command in wpctl pactl pw-record gtk-launch wl-copy xdg-open systemd-run; do
  command -v "$command" >/dev/null || { echo "MISSING command: $command"; exit 1; }
done
echo "commands: ok"
systemd-analyze verify /usr/lib/systemd/user/lazyrmt.service && echo "service file: ok"
if udevadm verify --help >/dev/null 2>&1; then
  udevadm verify /usr/lib/udev/rules.d/70-lazyrmt.rules >/dev/null && echo "udev rule: ok"
fi

git config --global --add safe.directory '*'
rm -rf /tmp/work && git clone -q "$src" /tmp/work && cd /tmp/work
/usr/bin/python3 -m venv --system-site-packages /tmp/venv
# Only the test tools: the libraries under test must come from the distribution.
/tmp/venv/bin/pip install -q --disable-pip-version-check pytest pytest-asyncio
# Not piped into tail: a pipeline reports only its last command, which would
# turn failing tests into a pass.
if ! /tmp/venv/bin/python -m pytest -q -p no:cacheprovider >/tmp/tests.log 2>&1; then
  tail -60 /tmp/tests.log
  echo "RESULT: tests failed"
  exit 1
fi
tail -3 /tmp/tests.log

cd /
remove
for path in /usr/bin/lazyrmt /usr/share/lazyrmt /usr/lib/systemd/user/lazyrmt.service; do
  [ ! -e "$path" ] || { echo "left behind: $path"; exit 1; }
done
echo "removal: ok"
echo "RESULT: passed"
