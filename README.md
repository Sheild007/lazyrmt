# Phone Remote

Control a Linux (GNOME, Wayland) laptop from an iPhone or Android browser.

![Remote, media, windows and laptop screens](docs/screens.png)

## Why

Pausing a video, turning the volume down or opening an app should not need the
laptop's mouse and keyboard. Nothing is installed on the phone, nothing leaves
the local network, and the app looks and behaves like an iOS app.

## Use

On the laptop:

```sh
./remote start    # leave running (or start it automatically, see below)
./remote pair     # in a second terminal: shows the address and a six digit code
```

On the phone, connected to the same Wi-Fi:

1. Open the address in Safari or Chrome.
2. Add it to the home screen (below), and open it from the new icon.
3. Type the code. It works for two minutes and five tries.

`./remote unpair` signs every phone out.

### Add to the home screen

- **iPhone:** Share, then *Add to Home Screen*, keep *Open as Web App* on.
  `http://fedora.local:8765` keeps working if the laptop's IP address changes.
- **Android:** Chrome only installs apps served over HTTPS. For a full screen
  app, open `chrome://flags/#unsafely-treat-insecure-origin-as-secure`, add the
  laptop's address (for example `http://192.168.8.101:8765`), enable it,
  relaunch, then *Add to Home screen* and *Install*. Without this you get a
  shortcut that shows the address bar. Use the IP address; Android may not open
  `.local` names.

### What it does

| Screen | Controls |
|---|---|
| Remote | Trackpad, Super, GNOME and web search, typing, Escape, volume |
| Media | Cover art, seek, play, previous and next, player switch, volume, microphone mute |
| Apps | Open any app; switch, close, tile and maximize windows; change workspace |
| Laptop | Brightness, lock, sleep, restart, shut down, pointer speed, scroll direction |

Trackpad gestures: tap to click, tap with two fingers to right-click, drag two
fingers to scroll, tap then drag to move or select things.

**While the laptop is locked, only volume and media controls work.**

### Limits

- Typing assumes the US keyboard layout. Emoji, Urdu and other text it cannot
  type is pasted, which replaces what was on the laptop's clipboard.
- The phone cannot wake a sleeping laptop or turn it on.
- Sleep is refused while something keeps the laptop awake, such as playing media.
- Brightness changes the built-in screen only, not an external monitor.
- Restart and shut down show GNOME's own countdown on the laptop.
- iPhones do not vibrate on taps; iOS does not let web pages do that.

## Install

Fedora Workstation packages (usually present already):

```sh
sudo dnf install python3-evdev python3-gobject gtk4 wireplumber wl-clipboard qrencode
```

Then, in the project folder:

```sh
/usr/bin/python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt
```

`/usr/bin/python3` matters: another Python in `PATH`, such as Anaconda's, cannot
see the system's evdev and PyGObject.

### Start automatically

```sh
mkdir -p ~/.config/systemd/user
cp phone-remote.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now phone-remote
journalctl --user -u phone-remote -f   # logs
```

Stop any `./remote start` running in a terminal first, as both use port 8765.

## Security

Anyone who controls this app controls the laptop, so:

- A phone must be paired with a code shown on the laptop. Only a hash of each
  phone's token is stored, in `~/.config/phone-remote`.
- Requests from other websites and foreign host names are refused.
- There is a fixed list of actions and no way to run a command. Note that a
  paired phone can type into a terminal, so treat it like the keyboard.
- The connection is plain HTTP. Someone else on your Wi-Fi could read what you
  type or take over the session. Use a strong Wi-Fi password, do not type
  passwords through the remote, and never expose the port to the internet.

## Troubleshooting

**The phone cannot open the page.** Check that it is on the same Wi-Fi and that
the server is running. Guest networks and "AP isolation" stop devices reaching
each other.

**The home screen icon stopped connecting.** The laptop's IP address probably
changed. The icon and its pairing belong to one address, so give the laptop a
fixed one: reserve it in the router's admin page (`http://192.168.8.1` on the
Zong device), or set it on the connection:

```sh
nmcli connection show --active      # find the connection's name
nmcli connection modify "Wired connection 2" ipv4.method manual \
  ipv4.addresses 192.168.8.101/24 ipv4.gateway 192.168.8.1 ipv4.dns 192.168.8.1
nmcli connection up "Wired connection 2"
```

A USB modem can come back under a new connection name after replugging; the
router reservation avoids that.

**Permission denied on `/dev/uinput`.** Give the logged-in user access (the
file name must sort before `73-seat-late.rules`):

```sh
echo 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"' |
  sudo tee /etc/udev/rules.d/70-phone-remote.rules
sudo udevadm control --reload && sudo udevadm trigger
```

**A window button does nothing or reports a missing shortcut.** The buttons press
your GNOME shortcuts; set one in Settings, Keyboard.

## Development

```sh
.venv/bin/python -m pytest   # server
npm test                     # web app; needs Node, no packages
```

Tests use fake devices, so they never move your pointer or change settings.

| Path | Contents |
|---|---|
| `server/` | Web server, pairing, lock guard, input, audio, media, apps, desktop |
| `web/` | The phone app: plain HTML, CSS and ES modules, no build step |
