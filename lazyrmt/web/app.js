import { attachApps } from "./apps.js";
import { Connection } from "./connection.js";
import { setIcon } from "./icon.js";
import { attachKeyboard } from "./keyboard.js";
import { attachMedia } from "./media.js";
import { attachSpeaker } from "./speaker.js";
import { attachSwitcher } from "./switcher.js";
import { attachSystem } from "./system.js";
import { attachTrackpad } from "./trackpad.js";
import { attachVolume } from "./volume.js";

const TOKEN = "remote.token";
const $ = (id) => document.getElementById(id);

// Storage can throw in private windows; the app then forgets the pairing when
// it is closed but otherwise works.
const memory = new Map();
export const storage = {
  get(key) {
    try { return localStorage.getItem(key) ?? memory.get(key) ?? null; } catch { return memory.get(key) ?? null; }
  },
  set(key, value) {
    memory.set(key, value);
    try { localStorage.setItem(key, value); } catch { /* kept in memory */ }
  },
  remove(key) {
    memory.delete(key);
    try { localStorage.removeItem(key); } catch { /* nothing stored */ }
  },
};

let connection = null;

export function send(message) {
  return connection?.send(message) ?? false;
}

// Android only: iOS offers web pages no way to vibrate from a script.
function tick() {
  navigator.vibrate?.(8);
}

let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 3000);
}

const STATUS = { connecting: "Connecting…", connected: "Connected", offline: "Reconnecting…" };

function showStatus(state) {
  $("status").dataset.state = state;
  $("status").textContent = STATUS[state];
  // The list may be missing if the screen was opened while disconnected.
  if (state === "connected" && !$("tab-apps").hidden) apps.refresh();
}

function showState(state) {
  document.body.classList.toggle("locked", state.locked);
  if (state.locked) {
    trackpad.cancel();
    keyboard.close();
    system.close();
    switcher.abort();
  }
  system.render(state.brightness);
  $("locked-note").hidden = !state.locked;
  volume.render(state.audio);
  media.render(state.media);
  speaker.render(state.speaker === true);
  showMicrophone(state.audio?.mic_muted ?? null);
}

function showMicrophone(muted) {
  const button = $("mic");
  button.hidden = muted === null;
  button.setAttribute("aria-pressed", muted === true);
  setIcon(button, muted ? "mic-off" : "mic");
  button.querySelector("span").textContent = muted ? "Microphone muted" : "Microphone on";
}

function showTab(name) {
  keyboard.close();
  switcher.abort();
  trackpad.cancel();
  if (name === "apps") apps.refresh();
  for (const tab of document.querySelectorAll("[role=tab]")) {
    const selected = tab.dataset.tab === name;
    tab.setAttribute("aria-selected", selected);
    $(`tab-${tab.dataset.tab}`).hidden = !selected;
  }
}

function showPairing(error = "") {
  speaker.stop();
  connection?.stop();
  connection = null;
  keyboard.close();
  system.close();
  $("app").hidden = true;
  $("pair").hidden = false;
  $("pair-error").textContent = error;

  const standalone = navigator.standalone || matchMedia("(display-mode: standalone)").matches;
  const hint = $("install-hint");
  hint.hidden = standalone;
  const steps = /iPhone|iPad/.test(navigator.userAgent)
    ? "tap Share, then Add to Home Screen"
    : "open the browser menu, then Add to Home screen";
  hint.textContent = `To use it like an app, first ${steps}. Then pair from the new icon.`;
}

function showApp(token) {
  $("pair").hidden = true;
  $("app").hidden = false;
  connection?.stop();
  connection = new Connection({
    url: `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`,
    token,
    onStatus: showStatus,
    onMessage: (message) => {
      if (message.t === "state") showState(message);
      else if (message.t === "apps") apps.render(message.apps);
      else if (message.t === "error") toast(message.message);
    },
    onUnpaired: () => {
      storage.remove(TOKEN);
      showPairing("This phone is no longer paired.");
    },
    // Reload only if the laptop answers, so a laptop that is simply off does
    // not leave the app on the browser's error page.
    onStuck: async () => {
      try {
        if ((await fetch("/", { cache: "no-store" })).ok) location.reload();
      } catch { /* unreachable: keep retrying */ }
    },
  });
  connection.start();
}

let pairing = false;

async function pair(event) {
  event.preventDefault();
  if (pairing) return; // Pair tapped while the automatic submit is running
  const code = $("code").value.replace(/\D/g, "");
  if (code.length !== 6) {
    $("pair-error").textContent = "The code has six digits.";
    return;
  }
  const name = /iPhone|iPad|Android/.exec(navigator.userAgent)?.[0] ?? "Browser";
  pairing = true;
  try {
    const response = await fetch("/api/pair", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, name }),
    });
    if (response.status === 403) {
      $("pair-error").textContent = "Wrong or expired code. Run lazyrmt pair again if needed.";
      return;
    }
    if (!response.ok) throw new Error(response.statusText);
    const { token } = await response.json();
    storage.set(TOKEN, token);
    $("code").value = "";
    $("code").blur();
    showApp(token);
  } catch {
    $("pair-error").textContent = "Could not reach the laptop.";
  } finally {
    pairing = false;
  }
}

$("pair-form").addEventListener("submit", pair);
// The iPhone number pad has no Go key and can cover the button, so the sixth
// digit submits.
$("code").addEventListener("input", () => {
  if ($("code").value.replace(/\D/g, "").length === 6) $("pair-form").requestSubmit();
});

const trackpad = attachTrackpad(document.querySelectorAll(".trackpad"), send, tick);
const keyboard = attachKeyboard({ sheet: $("keyboard"), field: $("typing"), send, tick });
$("keyboard-open").addEventListener("click", () => keyboard.open());
$("search-open").addEventListener("click", () => {
  tick();
  send({ t: "search" });
  keyboard.open({ search: true });
});
$("keyboard-close").addEventListener("click", () => keyboard.close());
for (const slot of document.querySelectorAll("[data-volume]")) {
  slot.replaceWith($("volume-template").content.cloneNode(true));
}
const volume = attachVolume([...document.querySelectorAll(".volume")], send, tick);
const media = attachMedia($("tab-media"), send, tick);
const speaker = attachSpeaker($("sound-on"), { token: () => storage.get(TOKEN), tick, toast });
const apps = attachApps($("tab-apps"), send, (app) => {
  tick();
  toast(send({ t: "launch", app: app.id }) ? `Opening ${app.name}` : "Not connected");
});
const system = attachSystem({
  root: $("tab-system"),
  sheet: $("confirm"),
  send,
  tick,
  storage,
  pointer: trackpad,
});
for (const button of document.querySelectorAll("[data-window]")) {
  button.addEventListener("click", () => {
    tick();
    send({ t: "window", action: button.dataset.window });
  });
}
const switcher = attachSwitcher(document.querySelector(".switcher"), {
  send,
  tick,
  // A tap on the trackpad releases its button a moment later, which would
  // otherwise arrive after the switcher opened and cancel it.
  beforeOpen: () => trackpad.cancel(),
});
for (const choice of document.querySelectorAll("[data-view]")) {
  choice.addEventListener("click", () => {
    tick();
    switcher.abort();
    trackpad.cancel();
    for (const other of document.querySelectorAll("[data-view]")) {
      other.setAttribute("aria-selected", other === choice);
      $(`view-${other.dataset.view}`).hidden = other !== choice;
    }
  });
}
$("mic").addEventListener("click", () => {
  tick();
  send({ t: "mic_mute" });
});
for (const tab of document.querySelectorAll("[role=tab]")) {
  tab.addEventListener("click", () => {
    tick();
    showTab(tab.dataset.tab);
  });
}

// Closing the link while hidden makes the laptop release anything held, and
// avoids resuming with a socket that died during sleep.
document.addEventListener("visibilitychange", () => {
  if (document.hidden) connection?.stop();
  else connection?.start();
});

// iOS applies :active styles only when a touch listener exists.
document.addEventListener("touchstart", () => {}, { passive: true });

const saved = storage.get(TOKEN);
if (saved) showApp(saved);
else showPairing();
