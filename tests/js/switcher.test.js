import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";

import { CANCEL_PIXELS, Slide, STEP_PIXELS } from "../../lazyrmt/web/switcher.js";

let sent;
let slide;
beforeEach(() => {
  sent = [];
  slide = new Slide((action) => sent.push(action));
});

test("a quick touch opens and switches, like tapping Alt+Tab", () => {
  slide.start(100, 100);
  slide.end();
  assert.deepEqual(sent, ["open", "select"]);
});

test("one step per distance slid, in both directions", () => {
  slide.start(100, 100);
  slide.move(100 + STEP_PIXELS - 1, 100);
  assert.deepEqual(sent, ["open"]);
  slide.move(100 + STEP_PIXELS * 2, 100); // a fast swipe covers several apps
  slide.move(100 + STEP_PIXELS, 100);
  assert.deepEqual(sent, ["open", "next", "next", "previous"]);
});

test("trembling around a step does not flicker between apps", () => {
  slide.start(100, 100);
  for (const x of [141, 139, 141, 138, 140]) slide.move(x, 100);
  assert.deepEqual(sent, ["open", "next"]);
});

test("lifting far above or below the bar cancels", () => {
  for (const y of [100 - CANCEL_PIXELS - 1, 100 + CANCEL_PIXELS + 1]) {
    sent.length = 0;
    slide.start(100, 100);
    slide.move(300, y);
    slide.end();
    assert.deepEqual(sent, ["open", "cancel"]);
  }
});

test("coming back from the cancel area resumes without jumping", () => {
  slide.start(100, 100);
  slide.move(300, 100 + CANCEL_PIXELS + 1);
  slide.move(300, 100);
  slide.end();
  assert.deepEqual(sent, ["open", "select"]);
});

test("an interrupted touch cancels, once", () => {
  slide.start(100, 100);
  slide.abort();
  slide.abort();
  slide.end();
  slide.move(500, 100);
  assert.deepEqual(sent, ["open", "cancel"]);
});

test("nothing is sent without a touch", () => {
  slide.move(500, 100);
  slide.end();
  slide.abort();
  assert.deepEqual(sent, []);
});
