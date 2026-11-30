import assert from "node:assert/strict";
import { test } from "node:test";

import { choosePlayer, formatTime } from "../../lazyrmt/web/media.js";

test("times are shown like a music player", () => {
  assert.deepEqual([0, 9.9, 75, 3661, -4].map(formatTime), ["0:00", "0:09", "1:15", "1:01:01", "0:00"]);
});

test("the chosen player is kept while it exists", () => {
  const players = [{ id: "a" }, { id: "b" }];
  assert.equal(choosePlayer(players, "b").id, "b");
  assert.equal(choosePlayer(players, "gone").id, "a");
  assert.equal(choosePlayer([], "a"), null);
});
