# How lazyrmt works

A web app on the phone sends small messages over one WebSocket to a service on
the computer, which turns them into key presses, mouse movement and calls to the
desktop. Installing and using it is covered in the [README](../README.md).

## The whole picture

```mermaid
flowchart LR
    subgraph phone["Phone (browser or home screen app)"]
        ui["Web app<br/>plain HTML, CSS and ES modules"]
    end
    subgraph computer["Computer"]
        service["lazyrmt service<br/>Python, asyncio, aiohttp<br/>port 8765"]
        subgraph linux["Linux"]
            uinput["Kernel uinput<br/>virtual keyboard and mouse"]
            audio["PipeWire<br/>wpctl and pactl"]
            dbus["D-Bus<br/>logind, GNOME, MPRIS players"]
            apps["GTK and systemd<br/>app list and launching"]
        end
    end
    ui <-->|"HTTP and WebSocket on the local network"| service
    service -->|"input events"| uinput
    service <-->|"read, set, watch"| audio
    service <-->|"read, call, watch"| dbus
    service -->|"list and start"| apps
```

There is no cloud service and no build step. The service does little itself: the
kernel, PipeWire and GNOME do the work.

## Inside the service

```mermaid
flowchart TD
    main["main.py<br/>routes, security checks, one WebSocket per phone"]
    auth["auth.py<br/>pairing codes and tokens"]
    remote["remote.py<br/>validates each message and runs it"]
    guard["guard.py<br/>is the screen unlocked?"]
    input["input.py<br/>uinput keyboard and mouse"]
    switcher["switcher.py<br/>held Alt+Tab"]
    cache["cache.py<br/>re-read only after changes"]
    events["events.py<br/>pactl and D-Bus watchers"]
    readers["audio.py, media.py, apps.py, desktop.py<br/>talk to the desktop"]

    main --> auth
    main --> remote
    remote --> guard
    remote --> input
    remote --> switcher
    switcher --> input
    remote --> cache
    remote --> readers
    cache --> readers
    events -->|"something changed"| remote
    guard -->|"on lock: release all keys"| input
```

| File in `lazyrmt/` | Responsibility |
|---|---|
| `__main__.py` | The `lazyrmt` command: `start`, `pair`, `unpair`; wires the parts together |
| `main.py` | Web server, `Host` and `Origin` checks, WebSocket loop, state push, the `/audio` stream to the phone |
| `auth.py` | Pairing codes and per-phone tokens, stored in `~/.config/lazyrmt` |
| `remote.py` | The list of allowed actions, their validation, and the lock rule |
| `guard.py` | Reads the session and screen shield; blocks input unless confirmed unlocked |
| `input.py` | Creates the virtual keyboard and mouse; types and pastes text |
| `switcher.py` | Holds Alt while the phone's finger is down |
| `events.py` | Watches audio (`pactl subscribe`) and D-Bus signals |
| `cache.py` | Cached readings and playback position |
| `audio.py` | Volume and microphone through `wpctl` |
| `speaker.py` | Phone as a speaker: a virtual output (pactl), captured with `pw-record`; in *Both*, a delayed copy to the speakers |
| `media.py` | Players through MPRIS; cover art |
| `apps.py` | Installed apps, launching, web search |
| `desktop.py` | GNOME shortcuts, brightness, power |
| `logos.py` | Fetches a streaming site's own icon, for browser players that send no cover art |
| `assets.py` | Serves icons and cover art under random names |
| `bus.py` | Small D-Bus helpers |

| File in `lazyrmt/web/` | Responsibility |
|---|---|
| `app.js` | Screens, pairing, and connecting the parts |
| `connection.js` | The WebSocket: authentication, silence detection, reconnecting |
| `trackpad.js` | Touch gestures to mouse messages, one message per screen frame |
| `keyboard.js` | Mirrors a text field to the computer |
| `switcher.js` | Hold and slide app switcher |
| `volume.js`, `media.js`, `apps.js`, `system.js` | The controls on each screen |
| `speaker.js` | Plays the computer's sound: schedules 10 ms frames 50 ms ahead and reports the lag |
| `icon.js` | Changes an icon only when it differs, to avoid flicker |

## Pairing

```mermaid
sequenceDiagram
    actor You
    participant CLI as lazyrmt pair
    participant Disk as ~/.config/lazyrmt
    participant Service
    participant Phone

    You->>CLI: run on the computer
    CLI->>Disk: six digit code, expires in 120 s, 5 tries
    CLI-->>You: shows the address and code
    You->>Phone: type the code
    Phone->>Service: POST /api/pair
    Service->>Disk: count the try, compare the code
    Service->>Disk: delete the code, store a hash of a new token
    Service-->>Phone: token (256 random bits)
    Phone->>Service: open WebSocket, send token first
    Service-->>Phone: state, then one every second
```

`pair` is a separate process from the service, so they share the code through a
file that only your user can read. The token is checked again for every message,
so `lazyrmt unpair` cuts off a connected phone at once.

## One pointer movement

```mermaid
sequenceDiagram
    participant Finger
    participant Web as trackpad.js
    participant Main as main.py
    participant Remote as remote.py
    participant Kernel as uinput
    participant GNOME

    Finger->>Web: touch moves
    Web->>Web: add up movement until the next screen frame
    Web->>Main: {"t": "move", "dx": 4.5, "dy": -1.5}
    Main->>Main: queue, check token
    Main->>Remote: handle
    Remote->>Remote: unlocked? numbers valid?
    Remote->>Kernel: REL_X, REL_Y (fractions carried over)
    Kernel->>GNOME: ordinary mouse events
```

Actions run in their own task beside the receive loop. Typing a long text takes
seconds, and the connection must keep answering pings meanwhile.

## The lock guard

Virtual input goes to whatever is on screen, including the lock screen, another
user's login screen or a text console. So input is allowed only after a recent
reading shows that this user's graphical session is active, not locked, and the
GNOME screen shield is down. Anything else, including an error, means blocked.

```mermaid
sequenceDiagram
    participant Screen as GNOME screen shield
    participant Watch as events.py
    participant Guard as guard.py
    participant Input as input.py
    participant Phone

    Screen->>Watch: ActiveChanged(true)
    Watch->>Guard: block now
    Guard->>Input: release every held key and button
    Phone->>Guard: click
    Guard-->>Phone: refused, state says locked
    Note over Guard: backup reading every second
    Screen->>Watch: ActiveChanged(false)
    Watch->>Guard: read again
    Guard->>Guard: unlocked and active, so allow
```

- A reading older than 2.5 seconds counts as unknown.
- A reading that began before a block cannot undo it.
- If signals are unavailable, the state is read every 250 ms.
- Typing checks the guard before every character.

## State and change notifications

The phone receives the full state every second. The computer does not read it
every second:

```mermaid
flowchart LR
    pactl["pactl subscribe"] -->|"device changed"| audio["volume cache<br/>backup read: 30 s"]
    mpris["MPRIS signals"] -->|"player changed"| media["player cache<br/>backup read: 5 s"]
    shield["session and shield signals"] -->|"look again or block"| lock["lock guard<br/>backup read: 1 s"]
    own["your own tap"] -->|"invalidate"| audio
    own -->|"invalidate"| media
    audio --> push["state sent every second"]
    media -->|"position moved on by elapsed time"| push
    lock --> push
    light["brightness file<br/>read each time"] --> push
```

The watchers run only while a phone is connected. If one cannot start or exits,
its values are read every time instead. `pactl` "client" events are ignored,
because every volume reading creates them.

## Messages

The first message must be `{"t": "auth", "token": ...}`. After that:

| `t` | Fields | Does | While locked |
|---|---|---|---|
| `volume` | `level` 0 to 1 | Set speaker volume | **Works** |
| `mute` | | Toggle speaker mute | **Works** |
| `mic_mute` | | Toggle microphone mute | **Works** |
| `media` | `player`, `action` | Play or pause, next, previous | **Works** |
| `seek` | `player`, `position` | Jump to a time | **Works** |
| `move`, `scroll` | `dx`, `dy` | Pointer and wheel | Refused |
| `click` | `button` | Press and release | Refused |
| `button` | `button`, `down` | Hold or release | Refused |
| `key` | `keys` (up to 5) | Key combination | Refused |
| `text` | `backspace`, `insert` | Edit text as typed on the phone | Refused |
| `search` | | Open GNOME's overview | Refused |
| `web_search` | `query` | Search in the browser | Refused |
| `apps` | | Ask for the app list | Refused |
| `launch` | `app` | Start a listed app | Refused |
| `window` | `action` | Press your GNOME shortcut | Refused |
| `switcher` | `action` | open, next, previous, select, cancel | Refused |
| `brightness` | `level` | Built-in screen | Refused |
| `power` | `action` | lock, sleep, restart, shutdown | Refused |

The service answers with `state`, `apps` or `error`. A new action is refused on
a locked screen unless someone adds it to `ALLOWED_WHILE_LOCKED`.

### The sound stream

A second WebSocket, `/audio`, carries the computer's sound to the phone. It is
separate so that sound keeps flowing while the control socket is closed (the app
in the background). Its first message is `{"t": "listen", "token", "mode"}` with
`mode` `phone` or `both`; then the phone may send `{"t": "mode", "mode"}` and,
every 2 seconds, `{"t": "lag", "ms"}`. The service sends binary frames: 10 ms of
48 kHz 16-bit stereo PCM. It works while the computer is locked, like volume.
State includes `"speaker": true` where the system can do this.

Measured with an iPhone on a 4G dongle's Wi-Fi: capture 5 ms, network a few ms
with spikes to ~50 ms, the phone's 50 ms buffer and its 13 ms output, about
70 to 90 ms in all. In *Both*, the speakers get a copy delayed by the reported
lag (`module-loopback latency_msec`), re-set only when the lag moves by more than
20 ms, because each change is a short glitch.

The virtual output is a pactl module, which would outlive a crash and leave the
computer silent. So the service removes any left over when it starts, and the
systemd unit restarts it after a failure.

## Staying connected

- The service pings every 2 seconds and drops a phone that stops answering, then
  releases anything it held.
- The phone replaces a connection that has been silent for 4 seconds, closes it
  when the app is hidden, and reloads the page if iOS leaves new sockets stuck
  ([WebKit bug 308073](https://bugs.webkit.org/show_bug.cgi?id=308073)).
- Input made while disconnected is dropped, never replayed later.

## Security

| Threat | Defence |
|---|---|
| Someone else on the network | A token is needed; codes are short lived and limited to 5 tries |
| A website you visit | `Origin` must match on every change and WebSocket; strict content security policy |
| DNS rebinding | `Host` must be an IP address or this computer's own name |
| A paired phone doing too much | A fixed list of actions; no way to run a command; only listed apps start |
| Stolen files | Only token hashes are stored, readable by your user alone |
| A stuck key | Everything held is released on disconnect or lock; the switcher is cancelled first |

What is **not** protected: the connection is plain HTTP, so someone able to
watch your network can read what you type and take over the session. A paired
phone can type into a terminal, so treat it like the keyboard.

## Why it is built this way

- **uinput, not GNOME's remote desktop interface.** The devices behave like real
  hardware. GNOME's interface closes on lock and cannot type characters outside
  the keyboard layout either.
- **Paste for emoji and other scripts.** Neither route can type them, so they go
  through the clipboard and Shift+Insert, which also works in terminals.
- **Compare text, don't forward key presses.** Phone keyboards do not report
  reliable key events.
- **Your shortcuts, read from GNOME.** Window buttons keep working if you have
  changed them.
- **GNOME's session manager for restart and shut down.** It warns about unsaved
  work, which a direct power command would not.
- **Apps start in their own systemd scope**, so restarting the service does not
  close them.
- **A user service you enable yourself.** It opens a port that controls input.
- **Python.** The libraries are packaged by distributions, and the time is spent
  waiting on the system rather than computing.

## Performance

Measured on one laptop (Fedora 42, 2026) with a browser and a music player open:

| | Value |
|---|---|
| CPU, no phone connected | 0.16% of one core |
| CPU, phone connected, reading everything each time | 10.6% |
| CPU, phone connected, with change notifications | 1.2% |
| Handling one pointer movement | about 0.05 ms |
| Network round trip to the phone, a few readings | mostly 3 to 6 ms |

## Adding a control

1. Add a handler to `_actions` in `lazyrmt/remote.py` and validate its fields.
2. If it needs the desktop, put that code in the matching module.
3. Send the message from the web app; mark the element `data-unlocked` so it is
   dimmed on a locked screen.
4. Test with the fakes in `tests/fakes.py`; tests never move your pointer.
