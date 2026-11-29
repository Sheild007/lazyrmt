// Volume controls. The same control can appear on more than one screen.

// While a slider is being dragged, at most one message per interval is sent.
const SEND_EVERY_MS = 80;
// After release, reports from the laptop are ignored this long so the knob does
// not jump back to a value measured before the last change arrived.
const SETTLE_MS = 700;
const STEP = 0.05;

// Sends the first value at once, then the newest one at a steady rate, always
// ending with the final value.
export function throttled(send, interval, timers = globalThis) {
  let latest;
  let sent;
  let busy = false;
  const flush = () => {
    busy = latest !== sent;
    if (!busy) return;
    sent = latest;
    send(sent);
    timers.setTimeout(flush, interval);
  };
  return (value) => {
    latest = value;
    if (!busy) {
      sent = undefined;
      flush();
    }
  };
}

export function attachVolume(controls, send, tick) {
  let level = 0;
  let holdUntil = 0;
  const sendLevel = throttled((value) => send({ t: "volume", level: value }), SEND_EVERY_MS);

  const draw = (muted) => {
    for (const control of controls) {
      const slider = control.querySelector("input");
      slider.value = Math.round(level * 100);
      slider.style.setProperty("--level", `${level * 100}%`);
      if (muted === undefined) continue;
      const button = control.querySelector("[data-mute]");
      button.setAttribute("aria-pressed", muted);
      button.querySelector("use").setAttribute("href", `static/icons.svg#volume-${muted ? "x" : "2"}`);
    }
  };

  const change = (value) => {
    level = Math.min(Math.max(value, 0), 1);
    holdUntil = performance.now() + SETTLE_MS;
    sendLevel(level);
    draw(level > 0 ? false : undefined); // the laptop unmutes on a change
  };

  for (const control of controls) {
    control.querySelector("input").addEventListener("input", (event) => change(event.target.value / 100));
    for (const button of control.querySelectorAll("[data-step]")) {
      button.addEventListener("click", () => {
        tick();
        change(level + Number(button.dataset.step) * STEP);
      });
    }
    control.querySelector("[data-mute]").addEventListener("click", () => {
      tick();
      holdUntil = 0;
      send({ t: "mute" });
    });
  }

  return {
    render(audio) {
      for (const control of controls) control.classList.toggle("unavailable", !audio);
      if (!audio || performance.now() < holdUntil) return;
      level = audio.volume;
      draw(audio.muted);
    },
  };
}
