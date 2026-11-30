import assert from "node:assert/strict";
import { test } from "node:test";

import { matching } from "../../lazyrmt/web/apps.js";

test("filtering ignores case and puts names that start with the text first", () => {
  const apps = ["Gnome Files", "Files", "Firefox", "Terminal"].map((name) => ({ name }));
  assert.deepEqual(matching(apps, " fi ").map((a) => a.name), ["Files", "Firefox", "Gnome Files"]);
  assert.equal(matching(apps, "").length, 4);
  assert.deepEqual(matching(apps, "zzz"), []);
});
