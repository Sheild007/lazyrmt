import assert from "node:assert/strict";
import { test } from "node:test";

import { Schedule, toFloat } from "../../lazyrmt/web/speaker.js";

const FRAME = 0.01;
const close = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-9, `${actual} != ${expected}`);

test("frames play back to back, one buffer after the first arrived", () => {
  const schedule = new Schedule(50);
  close(schedule.place(1.0, FRAME), 1.05);
  close(schedule.place(1.01, FRAME), 1.06);
  close(schedule.place(1.015, FRAME), 1.07); // a little late: still on time
  assert.equal(schedule.underruns, 0);
});

test("a frame that arrives too late starts a new buffer and counts a dropout", () => {
  const schedule = new Schedule(50);
  schedule.place(1.0, FRAME); // plays 1.05 to 1.06
  close(schedule.place(1.2, FRAME), 1.25);
  assert.equal(schedule.underruns, 1);
});

test("audio buffered beyond the target is dropped", () => {
  const schedule = new Schedule(50);
  // The first frame came 30 ms late, so every later one waits 80 ms, not 50.
  let now = 1.0;
  schedule.place(now, FRAME);
  now -= 0.03;
  // The first frame always waits exactly the target, so the first check finds
  // nothing to trim; the second, after 4 s of audio, does.
  for (let i = 1; i < 400; i++) schedule.place((now += FRAME), FRAME);
  assert.ok(schedule.skip > 0.029 && schedule.skip < 0.031);
  // The next three frames (30 ms) are dropped, then the buffer is back to 50 ms.
  for (let i = 0; i < 3; i++) assert.equal(schedule.place((now += FRAME), FRAME), null);
  const at = schedule.place((now += FRAME), FRAME);
  close(at - now, 0.05);
});

test("a buffer at its target is left alone", () => {
  const schedule = new Schedule(50);
  let now = 1.0;
  for (let i = 0; i < 400; i++) schedule.place((now += FRAME), FRAME);
  assert.equal(schedule.skip, 0);
});

test("reports how long frames waited, then starts over", () => {
  const schedule = new Schedule(50);
  schedule.place(1.0, FRAME);
  schedule.place(1.01, FRAME);
  close(schedule.takeBuffered(), 50);
  close(schedule.takeBuffered(), 50); // nothing new: the target
});

test("PCM becomes two channels of floats", () => {
  const left = new Float32Array(2);
  const right = new Float32Array(2);
  toFloat(new Int16Array([16384, -32768, 0, 32767]), left, right);
  assert.deepEqual([...left], [0.5, 0]);
  assert.deepEqual([...right], [-1, 32767 / 32768]);
});
