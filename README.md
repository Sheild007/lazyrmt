# Phone Remote

Control a Linux (GNOME) computer from an iPhone or Android browser: trackpad,
keyboard, volume, media, apps, windows and power.

![Remote, media, windows and laptop screens](docs/screens.png)

## Why

Pausing a video, turning the volume down or opening an app should not need the
mouse and keyboard. Nothing is installed on the phone, there is no account or
cloud service, and the app can sit on the home screen like a native one.

## Will it work on my computer?

**Linux with the GNOME desktop only.** It needs:

- systemd
- GNOME, preferably a Wayland session (the default)
- PipeWire with WirePlumber, for volume
- your distribution's Python 3 (tested with 3.12 to 3.14)
- the US keyboard layout, for typing

| Computer | Status |
|---|---|
| Fedora 42, GNOME 48 (Wayland) | Developed and used here, with an iPhone |
| Fedora 43, Ubuntu 24.04 and 26.04, Debian 13, Arch Linux, with GNOME | Install steps and tests pass in clean containers; desktop control not tried |
| GNOME on X11 | Not tried. Pasting emoji and non-Latin text will not work |
| KDE Plasma, Xfce, Cinnamon and other desktops | Not supported: only volume and media work, because the remote cannot confirm the screen is unlocked and so blocks everything else |
| Linux without systemd | Not supported |
| FreeBSD, OpenBSD and other Unix systems | Not supported: they lack systemd |
| macOS, Windows, WSL | Not supported |

**Phone:** made for Safari on iOS 16.4 or newer and current Chrome on Android.
Tested on an iPhone; Android has not been tried on a real phone. The phone and
computer must be on the same network.

## Use

First time here? [Install](#install) it, then come back.

### 1. Start it on the computer

```sh
./remote start    # leave running, or set it to start automatically
./remote pair     # in a second terminal: shows the address and a six digit code
```

### 2. Open it on the phone

1. Connect to the same Wi-Fi as the computer.
2. Open the address that `pair` printed, such as `http://192.168.1.50:8765`.
3. Add it to the home screen (below) and open it from the new icon.
4. Type the code. It works for two minutes and five tries.

**iPhone:** in Safari tap Share, then *Add to Home Screen*, and keep *Open as
Web App* on. The `http://<computer-name>.local:8765` address keeps working if
the computer's IP address changes.

**Android:** Chrome only installs apps served over HTTPS. For a full screen app,
open `chrome://flags/#unsafely-treat-insecure-origin-as-secure`, add the
computer's address, enable the flag, relaunch, then choose *Add to Home screen*
and *Install*. This tells Chrome to trust that address, so add only your own.
Without it you get a shortcut that shows the address bar. Use the IP address;
Android may not open `.local` names.

### What you can do

| Screen | Controls |
|---|---|
| Remote | Trackpad, Super, search (GNOME or web), typing, Escape, volume |
| Media | Cover art, seek, play, previous and next, player switch, volume, microphone mute, and keys for the video in front (for sites such as Netflix) |
| Apps | Open any app. Under *Windows*: app switcher, close, tile and maximize, change workspace, and a second trackpad |
| Laptop | Brightness, lock, sleep, restart, shut down, pointer speed, scroll direction |

| Trackpad gesture | Result |
|---|---|
| Drag one finger | Move the pointer |
| Tap | Click |
| Tap twice | Double-click |
| Tap with two fingers | Right-click |
| Drag two fingers | Scroll |
| Tap, then touch again and drag | Drag or select |

The app switcher (Apps, then *Windows*) works like Alt+Tab:

| On the switcher bar | Result |
|---|---|
| Touch and hold | The switcher appears on the computer |
| Slide left or right | Move through the apps |
| Lift | Open the selected app (a quick tap goes to the previous app) |
| Slide up or down, then lift | Cancel |

In the typing panel, tap Ctrl, Alt, Shift or Super and then a letter to send a
shortcut.

**While the computer is locked, only volume and media controls work.**

### Commands

| Command | Does |
|---|---|
| `./remote start` | Run the server (port 8765) |
| `./remote pair` | Show a new pairing code |
| `./remote unpair` | Sign every phone out |

Add `--port 9000` to both `start` and `pair` to use another port.

## Install

### 1. Install the system packages

Fedora:

```sh
sudo dnf install git python3 python3-evdev python3-gobject gtk3 gtk4 \
  wireplumber pulseaudio-utils wl-clipboard xdg-utils qrencode
```

Ubuntu and Debian:

```sh
sudo apt install git python3 python3-venv python3-evdev python3-gi gir1.2-gtk-4.0 \
  libgtk-3-bin wireplumber pulseaudio-utils wl-clipboard xdg-utils qrencode
```

Arch Linux:

```sh
sudo pacman -S --needed git python python-evdev python-gobject gtk3 gtk4 \
  wireplumber libpulse wl-clipboard xdg-utils qrencode
```

`qrencode` is optional; it draws the QR code.

### 2. Set up the project

Clone or download this repository, open a terminal in its folder and run:

```sh
/usr/bin/python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt
```

Use `/usr/bin/python3` exactly. Another Python in your `PATH`, such as one from
Anaconda or pyenv, cannot see the system's `evdev` and GTK packages.

### 3. Allow the virtual keyboard and mouse

The server creates them through `/dev/uinput`. Check whether you already have
access:

```sh
test -w /dev/uinput && echo "ready" || echo "needs setup"
```

If it needs setup:

```sh
echo uinput | sudo tee /etc/modules-load.d/phone-remote.conf
echo 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"' |
  sudo tee /etc/udev/rules.d/70-phone-remote.rules
sudo modprobe uinput
sudo udevadm control --reload
sudo udevadm trigger --sysname-match=uinput
```

Run the check again; reboot if it still says "needs setup". The rule gives the
user sitting at the computer, and every program that user runs, permission to
create input devices. Keep the file name: it must sort before
`73-seat-late.rules`.

### 4. Open the firewall, if you have one

Fedora Workstation already allows the port. Otherwise, on a network you trust:

```sh
sudo ufw allow 8765/tcp                                          # ufw
sudo firewall-cmd --permanent --add-port=8765/tcp && sudo firewall-cmd --reload  # firewalld
```

Now [start and pair](#use).

### 5. Start automatically (optional)

From the project folder:

```sh
mkdir -p ~/.config/systemd/user
sed "s|%h/Documents/phone-remote|$PWD|" phone-remote.service \
  > ~/.config/systemd/user/phone-remote.service
systemctl --user daemon-reload
systemctl --user enable --now phone-remote
```

Stop any `./remote start` running in a terminal first, as both use the same
port. Logs: `journalctl --user -u phone-remote -f`. If you move the folder,
repeat these commands.

### Update

```sh
git pull
.venv/bin/pip install -r requirements.txt
systemctl --user restart phone-remote   # if it starts automatically
```

If you run `./remote start` yourself, stop it with Ctrl+C and start it again.
Then close and reopen the app on the phone.

### Uninstall

```sh
systemctl --user disable --now phone-remote
rm -f ~/.config/systemd/user/phone-remote.service
rm -rf ~/.config/phone-remote
sudo rm -f /etc/udev/rules.d/70-phone-remote.rules /etc/modules-load.d/phone-remote.conf
```

Close any firewall port you opened, then delete the project folder.

## Security

Anyone who controls this app controls the computer.

- A phone must be paired with a code shown on the computer. Only a hash of each
  phone's token is stored, in `~/.config/phone-remote`.
- Requests from other websites and foreign host names are refused.
- There is a fixed list of actions and no way to run a command. A paired phone
  can still type into a terminal, so treat it like the keyboard.
- **The connection is plain HTTP.** Someone else on the same network could read
  what you type or take over the session. Use it only on a network you trust,
  do not type passwords through it, and never expose the port to the internet.

## Limits

- Typing and letter shortcuts assume the US keyboard layout.
- Emoji and other text that layout cannot type is pasted, which replaces what
  was on the clipboard.
- The phone cannot wake a sleeping computer or turn it on.
- Sleep is refused while something keeps the computer awake, such as playing
  media.
- Brightness changes a laptop's built-in screen only, not external monitors.
- Restart and shut down show GNOME's own countdown on the computer.
- Web search uses Google.
- iPhones do not vibrate on taps.

## Troubleshooting

**`./remote start` stops with `UInputError`.** The server may not use
`/dev/uinput` yet. Do [step 3](#3-allow-the-virtual-keyboard-and-mouse).

**`No module named 'evdev'` or `'gi'`.** The environment was made without system
packages or with another Python. Delete `.venv` and repeat
[step 2](#2-set-up-the-project).

**The phone cannot open the page.** Check that both are on the same network,
the server is running, the firewall allows the port, and no VPN is active on the
phone. Guest networks and "AP isolation" stop devices reaching each other.

**It always says the computer is locked.** The server could not confirm an
unlocked GNOME session. This is expected on other desktops, when nobody is
logged in to the desktop, or when the server runs as a different user.

**The home screen icon stopped connecting.** The computer's IP address probably
changed, and the icon and its pairing belong to one address. Reserve a fixed
address for the computer in your router's settings, or on iPhone use the
`.local` address.

**Wrong characters appear.** Switch the computer to the US keyboard layout.

**Emoji or non-Latin text does not appear.** Check that `wl-clipboard` is
installed and that you are in a Wayland session.

**Volume controls are greyed out.** `wpctl get-volume @DEFAULT_AUDIO_SINK@` must
work; it needs PipeWire and WirePlumber.

**A window button reports a missing shortcut.** The buttons press your GNOME
shortcuts. Set one in Settings, Keyboard.

## Development

```sh
.venv/bin/python -m pytest   # server
npm test                     # web app; needs Node 22 or newer, no packages
```

Tests use fake devices, so they never move your pointer or change settings.

| Path | Contents |
|---|---|
| `server/` | Web server, pairing, lock guard, input, audio, media, apps, desktop |
| `web/` | The phone app: plain HTML, CSS and ES modules, no build step |
| `tests/` | Python and JavaScript tests |

## License

[MIT](LICENSE). The icons come from [Lucide](https://lucide.dev) and keep their
own ISC license ([web/LICENSE-icons.txt](web/LICENSE-icons.txt)).
