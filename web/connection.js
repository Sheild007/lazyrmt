// Keeps one authenticated WebSocket to the laptop alive.

export const UNAUTHORIZED = 4401;

// Arbitrary: a local connection normally opens in well under a second.
const CONNECT_TIMEOUT_MS = 4000;
// The laptop reports its state every second, so this much silence means the
// link is dead even if the socket still claims to be open.
const SILENCE_LIMIT_MS = 4000;
const RETRY_MS = [500, 1000, 2000, 3000];

export class Connection {
  constructor({ url, token, onMessage, onStatus, onUnpaired, onStuck, WebSocketImpl }) {
    this.options = { url, token, onMessage, onStatus, onUnpaired, onStuck };
    this.WebSocket = WebSocketImpl ?? globalThis.WebSocket;
    this.socket = null;
    this.running = false;
    this.ready = false;
    this.attempt = 0;
    this.stuck = 0;
  }

  start() {
    if (this.running) return;
    this.running = true;
    this.attempt = 0;
    this.#open();
  }

  stop() {
    this.running = false;
    clearTimeout(this.retryTimer);
    this.#drop();
  }

  // Input is dropped while disconnected rather than queued: replaying old
  // clicks and keystrokes later would do things nobody expects.
  send(message) {
    if (!this.ready) return false;
    this.socket.send(JSON.stringify(message));
    return true;
  }

  #open() {
    const socket = new this.WebSocket(this.options.url);
    this.socket = socket;
    this.options.onStatus("connecting");
    this.#expectSomethingWithin(CONNECT_TIMEOUT_MS);
    socket.onopen = () => socket.send(JSON.stringify({ t: "auth", token: this.options.token }));
    socket.onmessage = (event) => {
      this.attempt = 0;
      this.stuck = 0;
      this.#expectSomethingWithin(SILENCE_LIMIT_MS);
      const message = JSON.parse(event.data);
      if (message.t === "state" && !this.ready) {
        this.ready = true;
        this.options.onStatus("connected");
      }
      this.options.onMessage(message);
    };
    socket.onclose = (event) => {
      if (event.code === UNAUTHORIZED) {
        this.stop();
        this.options.onUnpaired();
        return;
      }
      this.#drop();
      this.#retry();
    };
  }

  #expectSomethingWithin(milliseconds) {
    clearTimeout(this.watchdog);
    this.watchdog = setTimeout(() => {
      // iOS Safari can leave every new WebSocket stuck in CONNECTING after the
      // app resumes, until the page is reloaded:
      // https://bugs.webkit.org/show_bug.cgi?id=308073
      if (this.socket.readyState === 0 && ++this.stuck >= 2) this.options.onStuck();
      this.#drop();
      this.#retry();
    }, milliseconds);
  }

  #drop() {
    clearTimeout(this.watchdog);
    this.ready = false;
    const socket = this.socket;
    if (!socket) return;
    this.socket = null;
    // Detach first so that closing on purpose does not schedule a retry.
    socket.onopen = socket.onmessage = socket.onclose = null;
    socket.close();
  }

  #retry() {
    if (!this.running) return;
    this.options.onStatus("offline");
    const delay = RETRY_MS[Math.min(this.attempt++, RETRY_MS.length - 1)];
    clearTimeout(this.retryTimer);
    this.retryTimer = setTimeout(() => this.#open(), delay);
  }
}
