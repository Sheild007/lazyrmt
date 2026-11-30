// The app switcher: touch to open it on the laptop, slide sideways to choose,
// lift to switch. Sliding up or down away from the bar cancels instead.

// Finger travel per app. Arbitrary: wide enough to stop on one app, short
// enough to reach several without lifting.
export const STEP_PIXELS = 40;
// How far above or below the starting point arms cancel. Larger than the bar is
// tall, so an unsteady sideways slide does not trigger it.
export const CANCEL_PIXELS = 80;

export class Slide {
  constructor(emit) {
    this.emit = emit;
    this.active = false;
    this.cancelling = false;
  }

  start(x, y) {
    if (this.active) return;
    this.active = true;
    this.cancelling = false;
    this.anchor = x; // where the last step was taken
    this.startY = y;
    this.emit("open");
  }

  move(x, y) {
    if (!this.active) return;
    this.cancelling = Math.abs(y - this.startY) > CANCEL_PIXELS;
    if (this.cancelling) {
      this.anchor = x; // coming back must not replay the travel made meanwhile
      return;
    }
    for (; x - this.anchor >= STEP_PIXELS; this.anchor += STEP_PIXELS) this.emit("next");
    for (; this.anchor - x >= STEP_PIXELS; this.anchor -= STEP_PIXELS) this.emit("previous");
  }

  end() {
    this.#finish(this.cancelling ? "cancel" : "select");
  }

  // The touch was taken away (a call, a system gesture, another screen).
  abort() {
    this.#finish("cancel");
  }

  #finish(action) {
    if (!this.active) return;
    this.active = false;
    this.emit(action);
  }
}

export function attachSwitcher(bar, { send, tick, beforeOpen }) {
  const label = bar.querySelector("span");
  const idle = label.textContent;
  const slide = new Slide((action) => {
    if (action === "next" || action === "previous") tick();
    send({ t: "switcher", action });
  });
  let finger = null;

  const draw = () => {
    bar.classList.toggle("active", slide.active && !slide.cancelling);
    bar.classList.toggle("cancelling", slide.active && slide.cancelling);
    if (!slide.active) label.textContent = idle;
    else label.textContent = slide.cancelling ? "Lift to cancel" : "Slide, then lift to open";
  };
  const finish = (event, how) => {
    if (event.pointerId !== finger) return;
    finger = null;
    slide[how]();
    draw();
  };

  bar.addEventListener("pointerdown", (event) => {
    if (finger !== null) return; // a second finger changes nothing
    finger = event.pointerId;
    bar.setPointerCapture(finger);
    beforeOpen();
    tick();
    slide.start(event.clientX, event.clientY);
    draw();
  });
  bar.addEventListener("pointermove", (event) => {
    if (event.pointerId !== finger) return;
    slide.move(event.clientX, event.clientY);
    draw();
  });
  bar.addEventListener("pointerup", (event) => finish(event, "end"));
  bar.addEventListener("pointercancel", (event) => finish(event, "abort"));
  // Also fires after pointerup, by which time the finger is already forgotten.
  bar.addEventListener("lostpointercapture", (event) => finish(event, "abort"));
  bar.addEventListener("contextmenu", (event) => event.preventDefault());

  return {
    abort() {
      finger = null;
      slide.abort();
      draw();
    },
  };
}
