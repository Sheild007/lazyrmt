import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";

import { Connection, UNAUTHORIZED } from "../../lazyrmt/web/connection.js";

let sockets;

class FakeSocket {
  constructor() {
    this.readyState = 0;
    this.sent = [];
    sockets.push(this);
  }
  send(data) { this.sent.push(JSON.parse(data)); }
  close() { this.readyState = 3; }
  open() { this.readyState = 1; this.onopen(); }
  receive(message) { this.onmessage({ data: JSON.stringify(message) }); }
}

function connect() {
  const events = { status: [], unpaired: 0, stuck: 0 };
  const connection = new Connection({
    url: "ws://laptop/ws",
    token: "secret",
    WebSocketImpl: FakeSocket,
    onMessage: () => {},
    onStatus: (status) => events.status.push(status),
    onUnpaired: () => events.unpaired++,
    onStuck: () => events.stuck++,
  });
  connection.start();
  return { connection, events };
}

beforeEach(() => {
  sockets = [];
  mock.timers.enable({ apis: ["setTimeout"] });
});
afterEach(() => mock.timers.reset());

test("authenticates first and sends input only once the laptop answers", () => {
  const { connection, events } = connect();
  sockets[0].open();
  assert.deepEqual(sockets[0].sent, [{ t: "auth", token: "secret" }]);
  assert.equal(connection.send({ t: "click" }), false);
  sockets[0].receive({ t: "state" });
  assert.equal(connection.send({ t: "click" }), true);
  assert.equal(events.status.at(-1), "connected");
});

test("a revoked token returns to pairing without retrying", () => {
  const { events } = connect();
  sockets[0].onclose({ code: UNAUTHORIZED });
  mock.timers.tick(10_000);
  assert.equal(events.unpaired, 1);
  assert.equal(sockets.length, 1);
});

test("reconnects after the link drops", () => {
  const { events } = connect();
  sockets[0].onclose({ code: 1006 });
  assert.equal(events.status.at(-1), "offline");
  mock.timers.tick(500);
  assert.equal(sockets.length, 2);
});

test("a silent link is replaced", () => {
  const { connection } = connect();
  sockets[0].open();
  sockets[0].receive({ t: "state" });
  mock.timers.tick(4000);
  assert.equal(connection.send({ t: "click" }), false);
  mock.timers.tick(500);
  assert.equal(sockets.length, 2);
});

test("repeatedly hanging connections ask for a reload", () => {
  const { events } = connect();
  mock.timers.tick(4000);
  assert.equal(events.stuck, 0);
  mock.timers.tick(500);
  mock.timers.tick(4000);
  assert.equal(events.stuck, 1);
});

test("stopping ends all retries", () => {
  const { connection } = connect();
  connection.stop();
  mock.timers.tick(60_000);
  assert.equal(sockets.length, 1);
});
