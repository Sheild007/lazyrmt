"""Plays the computer's sound on the phone: a virtual output that apps play into,
captured and handed out in small frames.

Modes: "phone" (the computer's speakers are silent) and "both" (the speakers
play too, delayed by the phone's lag so the two sound as one). Without a phone
listening, nothing here exists and sound goes to the speakers as usual.
"""

import asyncio
import contextlib
import logging
import os
import time

log = logging.getLogger("lazyrmt")

SINK = "lazyrmt_phone"
MODES = frozenset({"phone", "both"})
RATE = 48000
CHANNELS = 2
# 10 ms of 16-bit stereo. Measured on an iPhone over Wi-Fi: 10 ms frames gave
# no dropouts; smaller frames only add packets, the buffer hides the jitter.
FRAME_BYTES = RATE // 100 * CHANNELS * 2
# pw-record buffers 100 ms by default, which alone would put the phone 0.1 s
# behind. 5 ms makes PipeWire run the graph in 256-sample steps while capturing.
CAPTURE_LATENCY = "5ms"
# Frames waiting for a slow phone. Anything older is lag, so it is dropped.
QUEUE_FRAMES = 8
# A phone that reconnects (Wi-Fi blip, app switch) should not make the speakers
# blare for a moment, so routing waits this long before going back to them.
GRACE = 3.0
# "Both" re-creates the speaker delay when the phone's lag moves by more than
# this, but not more often than REDELAY_EVERY: each change is a short glitch
# on the speakers, and lag wobbles by a few ms all the time. 20 ms is about
# where an offset between two speakers starts to be heard as an echo.
REDELAY_MS = 20
REDELAY_EVERY = 10.0
DEFAULT_LAG_MS = 90  # measured end to end on an iPhone; used until the phone reports


async def pactl(*args):
    process = await asyncio.create_subprocess_exec(
        "pactl", *args,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        env={**os.environ, "LC_ALL": "C"},
    )
    output, error = await process.communicate()
    if process.returncode:
        raise OSError(f"pactl {args[0]} failed: {error.decode().strip()}")
    return output.decode().strip()


def capture_command():
    return (
        "pw-record", "--target", SINK, "-P", "{ stream.capture.sink=true }",
        "--rate", str(RATE), "--channels", str(CHANNELS), "--format", "s16",
        "--latency", CAPTURE_LATENCY, "-",
    )


class Routing:
    """Moves the computer's sound to the virtual output and back.

    pactl modules outlive this process, so a crash would leave the computer
    silent; `clean_up` at startup removes them (the service restarts on failure).
    """

    def __init__(self, run=pactl, clock=time.monotonic):
        self._run = run
        self._clock = clock
        self._sink = None      # module id of the virtual output
        self._loopback = None  # module id of the delayed copy to the speakers
        self._speakers = None  # the default output before we took over
        self._delay_ms = None
        self._delayed_at = None

    @property
    def active(self):
        return self._sink is not None

    async def clean_up(self):
        """Remove what an earlier run left behind."""
        for line in (await self._run("list", "short", "modules")).splitlines():
            fields = line.split("\t")
            if len(fields) > 2 and SINK in fields[2]:
                await self._run("unload-module", fields[0])

    async def apply(self, mode, lag_ms):
        if not self.active:
            await self._take_over()
        if mode == "phone":
            await self._drop_loopback()
        elif self._loopback is None or self._should_redelay(lag_ms):
            await self._drop_loopback()
            # module-loopback's latency_msec is the delay of the copy, measured
            # from the virtual output, so the speakers wait as long as the phone.
            self._loopback = await self._run(
                "load-module", "module-loopback", f"source={SINK}.monitor",
                f"sink={self._speakers}", f"latency_msec={round(lag_ms)}",
                "source_dont_move=true", "sink_dont_move=true",
            )
            self._delay_ms, self._delayed_at = lag_ms, self._clock()

    def _should_redelay(self, lag_ms):
        return (abs(lag_ms - self._delay_ms) > REDELAY_MS
                and self._clock() - self._delayed_at >= REDELAY_EVERY)

    async def _take_over(self):
        current = await self._run("get-default-sink")
        if current == SINK:  # left over from a run that could not clean up
            sinks = [line.split("\t")[1] for line in
                     (await self._run("list", "short", "sinks")).splitlines()]
            current = next((name for name in sinks if name != SINK), None)
        # Never ourselves: "both" would then feed the copy back into its source.
        self._speakers = current
        self._sink = await self._run(
            "load-module", "module-null-sink", f"sink_name={SINK}",
            # The monitor follows the sink's volume, so the remote's volume
            # slider still sets how loud the phone (and the speakers) play.
            'sink_properties=device.description="Phone (lazyrmt)" monitor.channel-volumes=true',
        )
        # Apps that follow the default output (nearly all) move over at once.
        await self._run("set-default-sink", SINK)

    async def _drop_loopback(self):
        if self._loopback is not None:
            loopback, self._loopback = self._loopback, None
            await self._run("unload-module", loopback)

    async def release(self):
        """Send sound back to the speakers."""
        if not self.active:
            return
        await self._drop_loopback()
        if self._speakers:
            with contextlib.suppress(OSError):  # the speakers may be unplugged
                await self._run("set-default-sink", self._speakers)
        sink, self._sink = self._sink, None
        await self._run("unload-module", sink)


class Speaker:
    """Shares one capture between every listening phone."""

    def __init__(self, routing=None, command=capture_command, grace=GRACE):
        self.routing = routing or Routing()
        self._command = command
        self._grace = grace
        self._listeners = {}  # queue -> (mode, lag_ms)
        self._capture = None
        self._release_later = None
        self._lock = asyncio.Lock()

    async def clean_up(self):
        with contextlib.suppress(OSError):
            await self.routing.clean_up()

    @contextlib.asynccontextmanager
    async def listen(self, mode):
        """Yield a queue of PCM frames while routing sound to the phone."""
        queue = asyncio.Queue(QUEUE_FRAMES)
        mode = mode if mode in MODES else "phone"
        self._listeners[queue] = (mode, DEFAULT_LAG_MS)
        try:
            await self.update(queue, mode=mode)
            yield queue
        finally:
            del self._listeners[queue]
            if not self._listeners:
                self._release_later = asyncio.create_task(self._release_after_grace())

    async def update(self, queue, mode=None, lag_ms=None):
        """A phone changed its mode or reported its lag. The newest request wins."""
        old_mode, old_lag = self._listeners[queue]
        mode = mode if mode in MODES else old_mode
        lag_ms = old_lag if lag_ms is None else min(max(float(lag_ms), 0), 1000)
        self._listeners[queue] = (mode, lag_ms)
        async with self._lock:
            if self._release_later:
                self._release_later.cancel()
                self._release_later = None
            await self.routing.apply(mode, lag_ms)
            if self._capture is None or self._capture.done():
                self._capture = asyncio.create_task(self._pump())

    async def _pump(self):
        process = await asyncio.create_subprocess_exec(
            *self._command(), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            while True:
                frame = await process.stdout.readexactly(FRAME_BYTES)
                for queue in self._listeners:
                    if queue.full():  # a slow phone gets the newest sound, not a backlog
                        queue.get_nowait()
                    queue.put_nowait(frame)
                # readexactly does not yield while data is waiting, so a burst
                # from the capture would otherwise starve the whole server.
                await asyncio.sleep(0)
        except asyncio.IncompleteReadError:
            log.warning("sound capture for the phone stopped")
        finally:
            if process.returncode is None:
                process.kill()
            # asyncio reports the exit only once the pipe is closed, and a pipe
            # holding unread sound never closes: drain it, or wait() never returns.
            await process.stdout.read()
            await process.wait()

    async def _release_after_grace(self):
        await asyncio.sleep(self._grace)
        # A phone that reconnects now cancels this task; the release itself must
        # not stop halfway, or a module could be left loaded with nobody tracking it.
        await asyncio.shield(self._release_if_unused())

    async def _release_if_unused(self):
        async with self._lock:
            if self._listeners:
                return
            if self._capture:
                self._capture.cancel()
                await asyncio.gather(self._capture, return_exceptions=True)
                self._capture = None
            await self.routing.release()

    async def close(self):
        """Stop at once, e.g. when the server shuts down."""
        if self._release_later:
            self._release_later.cancel()
        self._listeners.clear()
        with contextlib.suppress(OSError):
            await self._release_if_unused()
