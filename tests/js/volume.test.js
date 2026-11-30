import assert from "node:assert/strict";
import { mock, test } from "node:test";

import { throttled } from "../../lazyrmt/web/volume.js";

test("sends at once, then at a steady rate, ending with the final value", () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  const sent = [];
  const push = throttled((value) => sent.push(value), 80);
  push(1);
  push(2);
  push(3);
  assert.deepEqual(sent, [1]);
  mock.timers.tick(80);
  assert.deepEqual(sent, [1, 3]);
  mock.timers.tick(80);
  mock.timers.tick(500);
  assert.deepEqual(sent, [1, 3]);
  push(3); // the same value again after a pause is a new request
  assert.deepEqual(sent, [1, 3, 3]);
  mock.timers.reset();
});
