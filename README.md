# lazyrmt

Control a Linux (GNOME) computer from an iPhone or Android browser: trackpad,
keyboard, volume, media, apps, windows and power. It can also play the
computer's sound on the phone.

![Remote, media (with Play sound on), windows and laptop screens](docs/screens.png)

[Install](#install) · [Use](#use) · [How it works](docs/ARCHITECTURE.md)

## Why

Pausing a video, turning the volume down or opening an app should not need the
mouse and keyboard. Nothing is installed on the phone, there is no account or
cloud service, and the app can sit on the home screen like a native one.

This is an **early release**. Read [Security](#security) before using it.

## Will it work on my computer?

**Linux with the GNOME desktop only**, using systemd and PipeWire (the defaults
on current Fedora, Ubuntu and Debian), and the US keyboard layout for typing.

| Computer | Status |
|---|---|
| Fedora 42, GNOME 48 (Wayland) | Developed and used here, with an iPhone |
| Fedora 44 and 45, Ubuntu 24.04 and 26.04, Debian 13, with GNOME | The package installs and tests pass in clean containers; desktop control not tried |
| Arch Linux and other GNOME systems with systemd | No package; run [from source](#from-source) |
| GNOME on X11 | Not tried. Pasting emoji and non-Latin text will not work |
| KDE Plasma, Xfce, Cinnamon and other desktops | Not supported: only volume and media work, because the remote cannot confirm the screen is unlocked and so blocks everything else |
| Linux without systemd, FreeBSD and other Unix systems | Not supported |
| macOS, Windows, WSL | Not supported |

**Phone:** made for Safari on iOS 16.4 or newer and current Chrome on Android.
Tested on an iPhone; Android has not been tried on a real phone. The phone and
computer must be on the same network.

## Use

First time here? [Install](#install) it, then come back.

### 1. Start it on the computer

```sh
systemctl --user enable --now lazyrmt   # once: start now and at every login
lazyrmt pair                            # shows the address and a six digit code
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
| Media | Cover art, seek, play, previous and next, player switch, volume, microphone mute, keys for the video in front, and *Play sound on*: Laptop, Phone or Both (Linux) |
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

**Netflix and other sites not listed as a player:** a browser tells Linux about
one player at a time. Click the video once with the trackpad, then use the
*Video in front* buttons on the Media screen.

In the typing panel, tap Ctrl, Alt, Shift or Super and then a letter to send a
shortcut.

**The phone as a speaker (Linux):** on the Media screen, *Play sound on* sends
the computer's sound to the phone.

| Choice | Result |
|---|---|
| Laptop | Normal: sound from the computer |
| Phone | The computer is silent; the phone plays everything, including videos |
| Both | Both play; the computer is delayed by the phone's lag so they sound as one |

The phone plays about 70 to 90 ms behind the computer, which is not noticeable
on a video on the phone alone. Keep the app open: the sound stops a few
seconds after the phone closes it, and then goes back to the computer. The
volume slider sets the level; the phone's own buttons work too.

**While the computer is locked, only volume and media controls work.**

### Commands

| Command | Does |
|---|---|
| `lazyrmt pair` | Show a new pairing code |
| `lazyrmt unpair` | Sign every phone out |
| `lazyrmt start` | Run the server in a terminal (the service does this for you) |
| `lazyrmt --version` | Show the version |

To use another port than 8765, run `systemctl --user edit lazyrmt`, add the
lines below, restart it, and pass the same `--port` to `pair`:

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/lazyrmt start --port 9000
```

## Install

### Fedora

```sh
sudo dnf install https://github.com/Sheild007/lazyrmt/releases/latest/download/lazyrmt.noarch.rpm
```

### Ubuntu and Debian

```sh
curl -LO https://github.com/Sheild007/lazyrmt/releases/latest/download/lazyrmt_all.deb
sudo apt install ./lazyrmt_all.deb
```

Then [start it and pair your phone](#use).

The packages are **not signed** yet, so `dnf` warns that it skipped the check.
Each release lists checksums in `SHA256SUMS`; compare with
`sha256sum <downloaded file>` if you download first.

The package sets up access to the virtual keyboard and mouse. It does not start
the service or open your firewall, because both expose control of the computer.

### Firewall

Fedora Workstation already allows the port. If your firewall blocks the phone,
open it only on a network you trust:

```sh
sudo ufw allow lazyrmt          # ufw (Ubuntu, Debian)
sudo firewall-cmd --reload && sudo firewall-cmd --permanent --add-service=lazyrmt && sudo firewall-cmd --reload  # firewalld
```

### Update

Run the install command again (download the new file first on Ubuntu and
Debian), then:

```sh
systemctl --user restart lazyrmt
```

Close and reopen the app on the phone. Packages do not update by themselves yet.

### Uninstall

```sh
systemctl --user disable --now lazyrmt
sudo dnf remove lazyrmt     # or: sudo apt remove lazyrmt
rm -rf ~/.config/lazyrmt    # paired phones
```

Close any firewall port you opened.

### From source

For other distributions, or to change the code.

1. Install the dependencies:

   ```sh
   # Fedora
   sudo dnf install git python3 python3-aiohttp python3-evdev python3-gobject gtk3 gtk4 \
     wireplumber pulseaudio-utils wl-clipboard xdg-utils qrencode
   # Ubuntu and Debian
   sudo apt install git python3 python3-venv python3-aiohttp python3-evdev python3-gi \
     gir1.2-gtk-4.0 libgtk-3-bin wireplumber pulseaudio-utils wl-clipboard xdg-utils qrencode
   # Arch Linux
   sudo pacman -S --needed git python python-aiohttp python-evdev python-gobject gtk3 gtk4 \
     wireplumber libpulse wl-clipboard xdg-utils qrencode
   ```

2. Clone the project and set it up:

   ```sh
   git clone https://github.com/Sheild007/lazyrmt.git
   cd lazyrmt
   /usr/bin/python3 -m venv --system-site-packages .venv
   .venv/bin/pip install -r requirements.txt
   ```

   Use `/usr/bin/python3` exactly. Another Python in your `PATH`, such as one
   from Anaconda or pyenv, cannot see the system's libraries.

3. Allow the virtual keyboard and mouse, unless
   `test -w /dev/uinput && echo ready` already prints `ready`:

   ```sh
   sudo install -m 644 packaging/70-lazyrmt.rules /etc/udev/rules.d/
   sudo install -m 644 packaging/modules-load.conf /etc/modules-load.d/lazyrmt.conf
   sudo modprobe uinput
   sudo udevadm control --reload
   sudo udevadm trigger --sysname-match=uinput
   ```

   Reboot if it is still not ready. The rule lets the user at the computer, and
   every program that user runs, create input devices.

4. Run `./run start`, and `./run pair` in a second terminal. Open the firewall
   port with `sudo ufw allow 8765/tcp` or
   `sudo firewall-cmd --permanent --add-port=8765/tcp && sudo firewall-cmd --reload`
   if needed.

5. Optional, to start at login:

   ```sh
   mkdir -p ~/.config/systemd/user
   sed "s|/usr/bin/lazyrmt|\"$PWD/run\"|" packaging/lazyrmt.service \
     > ~/.config/systemd/user/lazyrmt.service
   systemctl --user daemon-reload
   systemctl --user enable --now lazyrmt
   ```

## Security

Anyone who controls this app controls the computer.

- A phone must be paired with a code shown on the computer. Only a hash of each
  phone's token is stored, in `~/.config/lazyrmt`.
- Requests from other websites and foreign host names are refused.
- There is a fixed list of actions and no way to run a command. A paired phone
  can still type into a terminal, so treat it like the keyboard.
- **The connection is plain HTTP.** Someone else on the same network could read
  what you type, hear the sound sent to the phone, or take over the session. Use it only on a network you trust,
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
- Playing sound on the phone needs Linux with PipeWire. Games and calls cannot
  be delayed to match, so in those the phone is 70 to 90 ms late.
- iPhones do not vibrate on taps.

## Troubleshooting

Logs: `journalctl --user -u lazyrmt -f`.

**The service stops with `UInputError`.** It may not use `/dev/uinput` yet. Log
out and in, or reboot.

**`No module named 'evdev'` or `'gi'` (from source).** The environment was made
without system packages or with another Python. Delete `.venv` and set it up
again.

**The phone cannot open the page.** Check that both are on the same network,
the service is running (`systemctl --user status lazyrmt`), the firewall allows
the port, and no VPN is active on the phone. Guest networks and "AP isolation"
stop devices reaching each other.

**It always says the computer is locked.** The service could not confirm an
unlocked GNOME session. This is expected on other desktops, when nobody is
logged in to the desktop, or when it runs as a different user.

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

How the parts fit together, the message list and the design decisions are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

```sh
.venv/bin/python -m pytest   # server
npm test                     # web app; needs Node 22 or newer, no packages
./packaging/build.sh         # builds the .rpm and .deb into dist/
```

Tests use fake devices, so they never move your pointer or change settings.
Pushing a tag such as `v0.1.0` makes GitHub build the packages and prepare a
draft release; the tag must match `__version__` in `lazyrmt/__init__.py`.

| Path | Contents |
|---|---|
| `lazyrmt/` | Web server, pairing, lock guard, input, audio, media, apps, desktop |
| `lazyrmt/web/` | The phone app: plain HTML, CSS and ES modules, no build step |
| `packaging/` | Package description, service, device rule, firewall profiles |
| `tests/` | Python and JavaScript tests |

## License

[MIT](LICENSE). The icons come from [Lucide](https://lucide.dev) and keep their
own ISC license ([lazyrmt/web/LICENSE-icons.txt](lazyrmt/web/LICENSE-icons.txt)).
