Control a Linux (GNOME) computer from an iPhone or Android browser.

## New in 0.3.0: the phone as a speaker

On the Media screen, *Play sound on* sends the computer's sound to the phone:
**Laptop**, **Phone** (the computer is silent) or **Both** (the computer is
delayed to match the phone, so they sound as one). The phone plays about 70 to
90 ms behind, which keeps videos in sync. Keep the app open; when it closes, the
sound goes back to the computer within a few seconds. Needs PipeWire, the
default on current Fedora, Ubuntu and Debian.

## Install

Fedora:

```sh
sudo dnf install https://github.com/Sheild007/lazyrmt/releases/latest/download/lazyrmt.noarch.rpm
```

Ubuntu and Debian:

```sh
curl -LO https://github.com/Sheild007/lazyrmt/releases/latest/download/lazyrmt_all.deb
sudo apt install ./lazyrmt_all.deb
```

Then, as your normal user:

```sh
systemctl --user enable --now lazyrmt
lazyrmt pair
```

See the [README](https://github.com/Sheild007/lazyrmt#readme) for the firewall,
updating and removing.

## Before you use it

- This is an early release. Remote control of a real desktop has only been used
  on Fedora with an iPhone; other systems are checked by automated tests.
- The packages are not signed, so `dnf` warns that it skipped the check.
  Compare downloads with `SHA256SUMS`.
- The connection is plain HTTP. Use it only on a network you trust.
