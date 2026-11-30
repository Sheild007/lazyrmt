import assert from "node:assert/strict";
import { test } from "node:test";

import { setIcon } from "../../lazyrmt/web/icon.js";

test("the icon is touched only when it changes", () => {
  let href = "static/icons.svg#play";
  let writes = 0;
  const use = {
    getAttribute: () => href,
    setAttribute: (_, value) => {
      href = value;
      writes++;
    },
  };
  const button = { querySelector: () => use };
  setIcon(button, "play");
  setIcon(button, "play");
  assert.equal(writes, 0);
  setIcon(button, "pause");
  setIcon(button, "pause");
  assert.equal(writes, 1);
  assert.equal(href, "static/icons.svg#pause");
});
