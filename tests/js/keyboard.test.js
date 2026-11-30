import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";

import { edit, SENTINEL as S, TypingSession } from "../../lazyrmt/web/keyboard.js";

let sent;
let session;
beforeEach(() => {
  sent = [];
  session = new TypingSession((message) => sent.push(message));
});

// What the laptop's text would be after applying every message.
function laptop(start = "") {
  const segmenter = new Intl.Segmenter();
  const parts = Array.from(segmenter.segment(start), (p) => p.segment);
  for (const message of sent) {
    parts.splice(parts.length - message.backspace, message.backspace);
    parts.push(...Array.from(segmenter.segment(message.insert), (p) => p.segment));
  }
  return parts.join("");
}

test("typing and autocorrect end with the same text on the laptop", () => {
  for (const value of ["t", "te", "teh", "the ", "the c", "the cat"]) session.change(S + value);
  assert.equal(laptop(), "the cat");
});

test("backspace in an empty field reaches the laptop, repeatedly", () => {
  assert.equal(session.change(""), S);
  session.change("");
  assert.deepEqual(sent, [
    { t: "text", backspace: 1, insert: "" },
    { t: "text", backspace: 1, insert: "" },
  ]);
});

test("clearing the whole field does not delete the invisible character on the laptop", () => {
  session.change(S + "ab");
  assert.equal(session.change(""), S);
  assert.equal(sent.at(-1).backspace, 2);
  session.change(S + "ab");
  assert.equal(session.change("x"), S + "x");
  assert.deepEqual(sent.at(-1), { t: "text", backspace: 2, insert: "x" });
});

test("emoji count as one character", () => {
  assert.deepEqual(edit(S + "a👨‍👩‍👧", S + "a"), { same: 2, backspace: 1, insert: "" });
});

test("a held modifier turns the next letter into a shortcut", () => {
  session.toggle("ctrl");
  assert.equal(session.change(S + "C"), S);
  assert.deepEqual(sent, [{ t: "key", keys: ["ctrl", "c"] }]);
  assert.equal(session.modifiers.size, 0);
});

test("a modifier with a symbol that is not a key types the symbol", () => {
  session.toggle("ctrl");
  session.change(S + "?");
  assert.deepEqual(sent, [{ t: "text", backspace: 0, insert: "?" }]);
});

test("Enter starts a fresh line", () => {
  session.change(S + "ls");
  assert.equal(session.change(S + "ls\n"), S);
});

test("special keys include held modifiers", () => {
  session.toggle("alt");
  session.press("tab");
  assert.deepEqual(sent, [{ t: "key", keys: ["alt", "tab"] }]);
});

test("long pastes are split into messages the laptop accepts", () => {
  session.change(S + "x".repeat(2500));
  assert.equal(sent.length, 3);
  assert.equal(laptop(), "x".repeat(2500));
});

test("no change sends nothing", () => {
  session.change(S);
  assert.deepEqual(sent, []);
});
