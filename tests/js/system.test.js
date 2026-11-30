import assert from "node:assert/strict";
import { test } from "node:test";

import { DEFAULTS, loadSettings } from "../../lazyrmt/web/system.js";

const stored = (value) => ({ get: () => value });

test("missing or damaged pointer settings fall back to defaults", () => {
  for (const value of [null, "", "not json", "null", '{"speed":"fast","naturalScroll":1}']) {
    assert.deepEqual(loadSettings(stored(value)), DEFAULTS, String(value));
  }
});

test("saved pointer settings are restored", () => {
  assert.deepEqual(loadSettings(stored('{"speed":2.2,"naturalScroll":false}')), {
    speed: 2.2,
    naturalScroll: false,
  });
});
