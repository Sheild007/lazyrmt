import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";

import { batched, DRAG_WINDOW_MS, Gestures, TAP_MS } from "../../lazyrmt/web/trackpad.js";

const DOWN = { t: "button", button: "left", down: true };
const UP = { t: "button", button: "left", down: false };
let sent;
let pad;

beforeEach(() => {
  mock.timers.enable({ apis: ["setTimeout"] });
  sent = [];
  pad = new Gestures((message) => sent.push(message));
  pad.speed = 1;
});
afterEach(() => mock.timers.reset());

function tap(time, id = 1) {
  pad.down(id, 10, 10, time);
  pad.up(id, time + 50);
}

test("a tap clicks once the drag window has passed", () => {
  tap(0);
  assert.deepEqual(sent, [DOWN]);
  mock.timers.tick(DRAG_WINDOW_MS);
  assert.deepEqual(sent, [DOWN, UP]);
});

test("two taps make a double click", () => {
  tap(0);
  tap(100);
  assert.deepEqual(sent, [DOWN, UP, { t: "click", button: "left" }]);
});

test("tap then move drags until the finger lifts", () => {
  tap(0);
  pad.down(1, 10, 10, 100);
  mock.timers.tick(1000);
  pad.move(1, 40, 10);
  assert.deepEqual(sent, [DOWN, { t: "move", dx: 30, dy: 0 }]);
  pad.up(1, 1200);
  assert.deepEqual(sent.at(-1), UP);
});

test("small jitter does not move the pointer, and none of a real movement is lost", () => {
  pad.down(1, 0, 0, 0);
  pad.move(1, 5, 0);
  assert.deepEqual(sent, []);
  pad.move(1, 12, 0);
  pad.move(1, 15, 0);
  assert.equal(sent.reduce((sum, m) => sum + m.dx, 0), 15);
  pad.up(1, 100);
  assert.equal(sent.length, 2);
});

test("a long still press does not click", () => {
  pad.down(1, 0, 0, 0);
  pad.up(1, TAP_MS + 1);
  assert.deepEqual(sent, []);
});

test("a two finger tap right-clicks", () => {
  pad.down(1, 0, 0, 0);
  pad.down(2, 50, 0, 10);
  pad.up(1, 60);
  pad.up(2, 70);
  assert.deepEqual(sent, [{ t: "click", button: "right" }]);
});

test("two fingers scroll, and the direction can be flipped", () => {
  for (const natural of [true, false]) {
    sent = [];
    pad.naturalScroll = natural;
    pad.down(1, 0, 100, 0);
    pad.down(2, 50, 100, 0);
    pad.move(1, 0, 70);
    pad.move(2, 50, 70);
    pad.up(1, 500);
    pad.move(2, 90, 70); // the remaining finger must not move the pointer
    pad.up(2, 600);
    assert.ok(sent.every((m) => m.t === "scroll"));
    const total = sent.reduce((sum, m) => sum + m.dy, 0);
    assert.equal(Math.sign(total), natural ? -1 : 1);
  }
});

test("a cancelled touch never leaves the button down", () => {
  tap(0);
  pad.down(1, 0, 0, 100);
  pad.cancel();
  assert.deepEqual(sent.at(-1), UP);
});

test("movement is merged per frame and clicks keep their order", () => {
  const out = [];
  const frames = [];
  const push = batched((m) => out.push(m), (f) => frames.push(f));
  push({ t: "move", dx: 1, dy: 2 });
  push({ t: "move", dx: 3, dy: 4 });
  assert.equal(out.length, 0);
  push({ t: "click", button: "left" });
  assert.deepEqual(out, [{ t: "move", dx: 4, dy: 6 }, { t: "click", button: "left" }]);
  assert.equal(frames.length, 1);
});
