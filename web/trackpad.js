// Turns touches on a surface into mouse messages, following the gestures of a
// laptop touchpad.

// A touch shorter than this that stays within TAP_SLOP pixels is a tap. Both
// values are arbitrary and tuned by feel.
export const TAP_MS = 250;
export const TAP_SLOP = 8;
// After a tap the button stays down this long, so that touching again and
// moving drags (tap-and-drag, as in libinput).
export const DRAG_WINDOW_MS = 180;
// Wheel units per pixel of finger travel; 120 units are one notch.
const SCROLL_UNITS_PER_PIXEL = 4;

export class Gestures {
  constructor(emit, timers = globalThis) {
    this.emit = emit;
    this.timers = timers;
    this.speed = 1.5;
    this.naturalScroll = true;
    this.pointers = new Map();
    this.gesture = null;
    this.releaseTimer = null;
    this.holding = false; // left button is down
  }

  down(id, x, y, time) {
    if (this.pointers.size === 0) {
      this.gesture = { start: time, fingers: 0, moved: false, drag: this.holding };
      // The earlier tap's release is cancelled: this touch may become a drag.
      this.timers.clearTimeout(this.releaseTimer);
    }
    this.pointers.set(id, { x, y, startX: x, startY: y });
    this.gesture.fingers = Math.max(this.gesture.fingers, this.pointers.size);
    if (this.pointers.size > 1 && this.gesture.drag) {
      this.gesture.drag = false;
      this.#release();
    }
  }

  move(id, x, y) {
    const pointer = this.pointers.get(id);
    if (!pointer) return;
    let dx = x - pointer.x;
    let dy = y - pointer.y;
    if (!this.gesture.moved) {
      dx = x - pointer.startX;
      dy = y - pointer.startY;
      if (Math.hypot(dx, dy) <= TAP_SLOP) return;
      // Everything since the touch began is applied, so nothing is lost.
      this.gesture.moved = true;
    }
    pointer.x = x;
    pointer.y = y;
    if (this.gesture.fingers === 1) {
      this.emit({ t: "move", dx: dx * this.speed, dy: dy * this.speed });
    } else if (this.gesture.fingers === 2) {
      // Each finger reports its own movement; dividing gives their average.
      const scale = (SCROLL_UNITS_PER_PIXEL / this.pointers.size) * (this.naturalScroll ? 1 : -1);
      // Wheel axes: positive is right and up. With natural scrolling the page
      // follows the fingers.
      this.emit({ t: "scroll", dx: -dx * scale, dy: dy * scale });
    }
  }

  up(id, time) {
    if (!this.pointers.delete(id) || this.pointers.size > 0) return;
    const { start, fingers, moved, drag } = this.gesture;
    const tap = !moved && time - start < TAP_MS;
    if (drag) {
      this.#release();
      // Second quick tap: the release above completed the first click.
      if (tap) this.emit({ t: "click", button: "left" });
    } else if (tap && fingers === 1) {
      this.holding = true;
      this.emit({ t: "button", button: "left", down: true });
      this.releaseTimer = this.timers.setTimeout(() => this.#release(), DRAG_WINDOW_MS);
    } else if (tap) {
      this.emit({ t: "click", button: fingers === 2 ? "right" : "middle" });
    }
  }

  cancel() {
    this.pointers.clear();
    this.timers.clearTimeout(this.releaseTimer);
    this.#release();
  }

  #release() {
    if (!this.holding) return;
    this.holding = false;
    this.emit({ t: "button", button: "left", down: false });
  }
}

// Touch events can arrive faster than the screen refreshes. Merging movement
// into one message per frame keeps the network from backing up.
export function batched(send, schedule = requestAnimationFrame) {
  const pending = new Map();
  let scheduled = false;
  const flush = () => {
    scheduled = false;
    for (const message of pending.values()) send(message);
    pending.clear();
  };
  return (message) => {
    if (message.t !== "move" && message.t !== "scroll") {
      flush(); // a click must not overtake the movement before it
      send(message);
      return;
    }
    const total = pending.get(message.t);
    if (total) {
      total.dx += message.dx;
      total.dy += message.dy;
    } else {
      pending.set(message.t, { ...message });
    }
    if (!scheduled) {
      scheduled = true;
      schedule(flush);
    }
  };
}

// All surfaces feed one recogniser, so the speed and scroll settings and a held
// button are shared between screens. Only one surface is visible at a time.
export function attachTrackpad(surfaces, send, onTap) {
  const gestures = new Gestures(batched(send));
  for (const surface of surfaces) {
    surface.addEventListener("pointerdown", (event) => {
      surface.setPointerCapture(event.pointerId);
      gestures.down(event.pointerId, event.clientX, event.clientY, event.timeStamp);
    });
    surface.addEventListener("pointermove", (event) => {
      gestures.move(event.pointerId, event.clientX, event.clientY);
    });
    surface.addEventListener("pointerup", (event) => {
      const wasHolding = gestures.holding;
      gestures.up(event.pointerId, event.timeStamp);
      if (gestures.holding && !wasHolding) onTap();
    });
    surface.addEventListener("pointercancel", () => gestures.cancel());
    surface.addEventListener("contextmenu", (event) => event.preventDefault());
  }
  return gestures;
}
