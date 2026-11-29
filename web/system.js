// Brightness, power and pointer settings.

import { throttled } from "./volume.js";

const SEND_EVERY_MS = 100;
const SETTLE_MS = 900;
export const DEFAULTS = { speed: 1.5, naturalScroll: true };
const KEY = "remote.pointer";

const CONFIRM = {
  sleep: ["Put the laptop to sleep? This phone cannot wake it.", "Sleep"],
  restart: ["Restart the laptop? It shows a countdown on its screen first.", "Restart"],
  shutdown: ["Shut down the laptop? This phone cannot turn it back on.", "Shut Down"],
};

export function loadSettings(storage) {
  try {
    const saved = JSON.parse(storage.get(KEY)) ?? {};
    return {
      speed: Number.isFinite(saved.speed) ? saved.speed : DEFAULTS.speed,
      naturalScroll: typeof saved.naturalScroll === "boolean" ? saved.naturalScroll : DEFAULTS.naturalScroll,
    };
  } catch {
    return { ...DEFAULTS };
  }
}

export function attachSystem({ root, sheet, send, tick, storage, pointer }) {
  const brightness = root.querySelector("#brightness");
  const speed = root.querySelector("#speed");
  const natural = root.querySelector("#natural");
  let holdUntil = 0;
  let pending = null;

  const fill = (slider) => {
    const share = (slider.value - slider.min) / (slider.max - slider.min);
    slider.style.setProperty("--level", `${share * 100}%`);
  };

  const sendBrightness = throttled((level) => send({ t: "brightness", level }), SEND_EVERY_MS);
  brightness.addEventListener("input", () => {
    holdUntil = performance.now() + SETTLE_MS;
    fill(brightness);
    sendBrightness(brightness.value / 100);
  });

  const settings = loadSettings(storage);
  Object.assign(pointer, settings);
  speed.value = settings.speed;
  natural.checked = settings.naturalScroll;
  fill(speed);
  // Safari draws a native iOS switch; other browsers need the styled one.
  natural.classList.toggle("styled", !("switch" in natural));
  const save = () => {
    pointer.speed = Number(speed.value);
    pointer.naturalScroll = natural.checked;
    fill(speed);
    storage.set(KEY, JSON.stringify({ speed: pointer.speed, naturalScroll: pointer.naturalScroll }));
  };
  speed.addEventListener("input", save);
  natural.addEventListener("change", save);

  const close = () => {
    pending = null;
    sheet.classList.remove("open");
  };
  for (const button of root.querySelectorAll("[data-power]")) {
    button.addEventListener("click", () => {
      tick();
      const action = button.dataset.power;
      if (!CONFIRM[action]) return send({ t: "power", action });
      pending = action;
      [sheet.querySelector("p").textContent, sheet.querySelector("[data-yes]").textContent] = CONFIRM[action];
      sheet.classList.add("open");
    });
  }
  sheet.querySelector("[data-yes]").addEventListener("click", () => {
    if (!pending) return; // a second tap while the sheet slides away
    tick();
    send({ t: "power", action: pending });
    close();
  });
  sheet.querySelector("[data-no]").addEventListener("click", close);
  sheet.addEventListener("click", (event) => {
    if (event.target === sheet) close();
  });

  return {
    close,
    render(level) {
      root.querySelector("#brightness-card").hidden = level === null || level === undefined;
      if (level === null || level === undefined || performance.now() < holdUntil) return;
      brightness.value = Math.round(level * 100);
      fill(brightness);
    },
  };
}
