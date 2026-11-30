#!/bin/sh
# Make /dev/uinput usable now instead of after the next boot. Each step may fail
# harmlessly, for instance in a container without udev.
modprobe uinput >/dev/null 2>&1 || true
udevadm control --reload >/dev/null 2>&1 || true
udevadm trigger --sysname-match=uinput >/dev/null 2>&1 || true

# Deliberately not enabled for anyone: it opens a network port that controls
# input, so each user has to choose that.
cat <<'MESSAGE'

lazyrmt is installed. As your normal user (not with sudo):

  systemctl --user enable --now lazyrmt   # start now and at every login
  lazyrmt pair                            # connect your phone

After an upgrade:  systemctl --user restart lazyrmt

MESSAGE
