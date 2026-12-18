// Plays the laptop's sound on the phone. The laptop sends 10 ms frames of
// 16-bit stereo PCM over a WebSocket; each is scheduled on the audio clock a
// small, steady distance ahead, so Wi-Fi hiccups do not reach the speaker.

const RATE = 48000;
// Audio held back to cover uneven arrival. Measured on an iPhone over a 4G
// dongle's Wi-Fi: arrival times spread by up to ~50 ms about every ten seconds,
// and 50 ms gave no dropouts. Less risks crackle; more is lag.
export const BUFFER_MS = 50;
// A frame scheduled closer than this to "now" may already be too late to play.
const MIN_LEAD_MS = 2;
// How often the buffer is checked for audio beyond the target. Arriving early
// (after a hiccup, or a laptop clock a little faster than the phone's) makes it
// grow; the excess is dropped, a frame at a time.
const TRIM_EVERY = 200;
const TRIM_SLACK_MS = 3;
// Capture (5 ms) plus the network, measured on the same setup: added to what the
// phone knows about itself to estimate the whole lag for the laptop.
const UPSTREAM_MS = 10;
const REPORT_EVERY_MS = 2000;
const RECONNECT_MS = 1000;
const UNAUTHORIZED = 4401;

// Decides when each frame plays, in seconds on the audio clock. Pure, for tests.
export class Schedule {
  constructor(bufferMs = BUFFER_MS) {
    this.buffer = bufferMs / 1000;
    this.next = null; // when the next frame starts
    this.skip = 0; // seconds of audio still to drop
    this.slack = Infinity;
    this.frames = 0;
    this.underruns = 0;
    this.aheadSum = 0;
    this.aheadCount = 0;
  }

  // Returns the start time for a frame of `duration` seconds, or null to drop it.
  place(now, duration) {
    // The tolerance absorbs rounding: 30 ms to drop is 0.02999… in floating point.
    if (this.skip >= duration - 1e-6) {
      this.skip -= duration;
      return null;
    }
    if (this.next === null || this.next < now + MIN_LEAD_MS / 1000) {
      if (this.next !== null) this.underruns++;
      this.next = now + this.buffer;
    }
    const at = this.next;
    this.next += duration;
    const ahead = at - now;
    this.aheadSum += ahead;
    this.aheadCount++;
    this.slack = Math.min(this.slack, ahead);
    if (++this.frames % TRIM_EVERY === 0) {
      if (this.slack > this.buffer + TRIM_SLACK_MS / 1000) this.skip = this.slack - this.buffer;
      this.slack = Infinity;
    }
    return at;
  }

  // Average time a frame waited, in ms, since the last call.
  takeBuffered() {
    const average = this.aheadCount ? (this.aheadSum / this.aheadCount) * 1000 : this.buffer * 1000;
    this.aheadSum = 0;
    this.aheadCount = 0;
    return average;
  }
}

export function toFloat(pcm, left, right) {
  for (let i = 0; i < left.length; i++) {
    left[i] = pcm[2 * i] / 32768;
    right[i] = pcm[2 * i + 1] / 32768;
  }
}

export function attachSpeaker(root, { token, tick, toast }) {
  const buttons = [...root.querySelectorAll("[data-output]")];
  let mode = "laptop";
  let context = null;
  let socket = null;
  let schedule = null;
  let reportTimer = null;
  let reconnectTimer = null;

  const draw = () => {
    for (const button of buttons) button.setAttribute("aria-selected", button.dataset.output === mode);
  };

  const lag = () => schedule.takeBuffered()
    + ((context.baseLatency || 0) + (context.outputLatency || 0)) * 1000 + UPSTREAM_MS;

  const play = (data) => {
    const pcm = new Int16Array(data);
    const length = pcm.length / 2;
    const at = schedule.place(context.currentTime, length / RATE);
    if (at === null) return;
    const buffer = context.createBuffer(2, length, RATE);
    toFloat(pcm, buffer.getChannelData(0), buffer.getChannelData(1));
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(context.destination);
    source.start(at);
  };

  const close = () => {
    clearTimeout(reconnectTimer);
    clearInterval(reportTimer);
    if (socket) {
      socket.onclose = null;
      socket.close();
      socket = null;
    }
  };

  const open = () => {
    close();
    schedule = new Schedule();
    socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/audio`);
    socket.binaryType = "arraybuffer";
    socket.onopen = () => {
      socket.send(JSON.stringify({ t: "listen", token: token(), mode }));
      reportTimer = setInterval(() => socket?.send(JSON.stringify({ t: "lag", ms: lag() })), REPORT_EVERY_MS);
    };
    socket.onmessage = (event) => play(event.data);
    socket.onclose = (event) => {
      socket = null;
      clearInterval(reportTimer);
      if (event.code === UNAUTHORIZED) {
        choose("laptop");
      } else if (mode !== "laptop") {
        reconnectTimer = setTimeout(open, RECONNECT_MS);
      }
    };
  };

  const choose = (next) => {
    mode = next;
    draw();
    if (mode === "laptop") {
      close();
      return;
    }
    // Created and resumed inside the tap: iOS only lets a page start sound then.
    if (!context) context = new AudioContext({ latencyHint: "interactive" });
    // iOS mutes Web Audio with the silent switch unless the page plays "media".
    if (navigator.audioSession) navigator.audioSession.type = "playback";
    context.resume();
    if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ t: "mode", mode }));
    else if (!socket) open();
  };

  for (const button of buttons) {
    button.addEventListener("click", () => {
      tick();
      if (button.dataset.output !== mode) choose(button.dataset.output);
    });
  }

  // iOS suspends the audio clock after an interruption such as a call.
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && context && mode !== "laptop") {
      context.resume().catch(() => toast("Tap Phone again to hear the laptop"));
    }
  });

  draw();
  return {
    render(available) {
      root.hidden = !available;
      if (!available && mode !== "laptop") choose("laptop");
    },
    stop: () => choose("laptop"),
  };
}
