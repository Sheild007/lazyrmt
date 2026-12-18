"""HTTP and WebSocket server for the phone."""

import asyncio
import ipaddress
import json
import logging
import socket
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import WSMsgType, web

from .assets import image_type

WEB = Path(__file__).resolve().parent / "web"

AUTH_TIMEOUT = 5
# aiohttp drops the connection if a ping goes unanswered for half this long, so
# a phone that vanishes mid-drag is noticed within about three seconds.
HEARTBEAT = 2.0
STATE_INTERVAL = 1.0
# These arrive in quick succession and change nothing shown on the phone, so
# they do not trigger a state update.
SILENT = frozenset({"move", "scroll", "switcher"})
UNAUTHORIZED = 4401  # private WebSocket close code, mirrors HTTP 401
# The sound stream re-reads the paired devices this often, not for every frame.
RECHECK_EVERY = 1.0

HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' https: data:; "
        "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    # Without this an installed app can keep running old files after an update.
    "Cache-Control": "no-cache",
}

REMOTE = web.AppKey("remote", object)
AUTH = web.AppKey("auth", object)
HOSTNAMES = web.AppKey("hostnames", frozenset)
SPEAKER = web.AppKey("speaker", object)

log = logging.getLogger("lazyrmt")


def host_allowed(header, hostnames):
    """Accept IP addresses and this computer's own names.

    This blocks DNS rebinding, where a website points its own domain at a
    local address; such a request carries that domain in the Host header.
    """
    try:
        host = urlsplit(f"//{header}").hostname or ""
    except ValueError:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return host.rstrip(".") in hostnames


def same_origin(request):
    origin = urlsplit(request.headers.get("Origin", ""))
    return origin.scheme in ("http", "https") and origin.netloc == request.headers.get("Host")


@web.middleware
async def check_source(request, handler):
    if not host_allowed(request.headers.get("Host", ""), request.app[HOSTNAMES]):
        raise web.HTTPForbidden(text="unknown host name")
    # Browsers attach Origin to POSTs and WebSocket handshakes, which is how a
    # request started by some other website is recognised.
    if (request.method != "GET" or request.path in ("/ws", "/audio")) and not same_origin(request):
        raise web.HTTPForbidden(text="cross-origin request")
    return await handler(request)


async def add_headers(_request, response):
    response.headers.update(HEADERS)


async def index(_request):
    return web.FileResponse(WEB / "index.html")


async def asset(request):
    # No token needed: the names are random and only sent to paired phones, and
    # an <img> element cannot attach one.
    path = request.app[REMOTE].assets.path(request.match_info["name"])
    if path is None:
        raise web.HTTPNotFound()
    try:
        data = await asyncio.to_thread(Path(path).read_bytes)
    except OSError:
        raise web.HTTPNotFound() from None
    kind = image_type(data)
    if kind is None:
        raise web.HTTPNotFound()
    return web.Response(body=data, content_type=kind)


async def pair(request):
    if request.content_type != "application/json":
        raise web.HTTPUnsupportedMediaType()
    try:
        body = await request.json()
        code, name = body["code"], body.get("name", "phone")
    except (ValueError, KeyError, TypeError, AttributeError):
        raise web.HTTPBadRequest(text="expected a JSON object with a code") from None
    token = request.app[AUTH].redeem(code, name)
    if token is None:
        raise web.HTTPForbidden(text="wrong or expired code")
    log.info("paired a new device")
    return web.json_response({"token": token})


async def _receive_token(ws):
    try:
        message = await ws.receive_json(timeout=AUTH_TIMEOUT)
        return message["token"] if message["t"] == "auth" else None
    except (asyncio.TimeoutError, TypeError, ValueError, KeyError):
        return None


async def websocket(request):
    remote, auth = request.app[REMOTE], request.app[AUTH]
    ws = web.WebSocketResponse(heartbeat=HEARTBEAT, max_msg_size=64 * 1024)
    await ws.prepare(request)
    token = await _receive_token(ws)
    if not auth.check(token):
        await ws.close(code=UNAUTHORIZED, message=b"not paired")
        return ws

    # Lets the phone offer "play on the phone" only where the computer can.
    extra = {"speaker": request.app[SPEAKER] is not None}
    async with remote.watching():
        await _serve(ws, remote, auth, token, extra)
    return ws


async def _serve(ws, remote, auth, token, extra):
    queue, changed = asyncio.Queue(), asyncio.Event()
    closing = []

    def disconnect_unpaired():
        # In a task of its own: closing ends the receive loop below, which
        # cancels the other tasks, and older aiohttp (3.9) would then never
        # send the close code that tells the phone to pair again.
        if not closing:
            closing.append(
                asyncio.create_task(ws.close(code=UNAUTHORIZED, message=b"not paired"))
            )

    async def push_state():
        while not ws.closed:
            if not auth.check(token):  # unpaired while connected
                disconnect_unpaired()
                return
            changed.clear()
            await ws.send_json({"t": "state", **await remote.state(), **extra})
            try:
                await asyncio.wait_for(changed.wait(), STATE_INTERVAL)
            except asyncio.TimeoutError:
                pass

    async def work():
        while True:
            message = await queue.get()
            if not auth.check(token):
                disconnect_unpaired()
                return
            try:
                result = await remote.handle(message)
            except (ValueError, OSError) as error:
                await ws.send_json({"t": "error", "message": str(error)})
                continue
            except Exception:
                log.exception("action failed")
                await ws.send_json({"t": "error", "message": "that did not work"})
                continue
            if isinstance(result, dict):
                await ws.send_json(result)
            if result is False or message["t"] not in SILENT:
                changed.set()

    # Actions run beside the receive loop: while a long text is being typed the
    # connection must still read pings, or the heartbeat would drop it.
    tasks = [asyncio.create_task(push_state()), asyncio.create_task(work())]
    try:
        async for received in ws:
            if received.type != WSMsgType.TEXT:
                continue
            try:
                queue.put_nowait(json.loads(received.data))
            except ValueError:
                await ws.send_json({"t": "error", "message": "invalid message"})
    finally:
        for task in tasks:
            task.cancel()
        # Must happen before any await: aiohttp cancels this handler when the
        # client disconnects, which would skip everything after the next await
        # and leave a mouse button or modifier stuck down.
        remote.release()
        await asyncio.gather(*tasks, *closing, return_exceptions=True)


async def audio(request):
    """Stream the computer's sound to a phone, which also picks the mode.

    The phone sends {"t": "listen", "token", "mode"} first, then "mode" and
    "lag" updates. Closing the socket gives the sound back to the speakers.
    """
    speaker, auth = request.app[SPEAKER], request.app[AUTH]
    if speaker is None:
        raise web.HTTPNotFound()
    ws = web.WebSocketResponse(heartbeat=HEARTBEAT, max_msg_size=4096)
    await ws.prepare(request)
    try:
        hello = await ws.receive_json(timeout=AUTH_TIMEOUT)
        token, mode = hello["token"], hello["mode"]
    except (asyncio.TimeoutError, TypeError, ValueError, KeyError):
        token = mode = None
    if not auth.check(token):
        await ws.close(code=UNAUTHORIZED, message=b"not paired")
        return ws

    async with speaker.listen(mode) as frames:
        async def forward():
            checked = asyncio.get_running_loop().time()
            while not ws.closed:
                frame = await frames.get()
                now = asyncio.get_running_loop().time()
                if now - checked > RECHECK_EVERY:
                    if not auth.check(token):
                        await ws.close(code=UNAUTHORIZED, message=b"not paired")
                        return
                    checked = now
                await ws.send_bytes(frame)

        sending = asyncio.create_task(forward())
        try:
            async for received in ws:
                if received.type != WSMsgType.TEXT:
                    continue
                try:
                    message = json.loads(received.data)
                    if message["t"] == "mode":
                        await speaker.update(frames, mode=message["mode"])
                    elif message["t"] == "lag":
                        await speaker.update(frames, lag_ms=_milliseconds(message["ms"]))
                except (ValueError, TypeError, KeyError):
                    continue  # a malformed update changes nothing
                except OSError as error:
                    log.warning("could not route sound to the phone: %s", error)
        finally:
            sending.cancel()
            await asyncio.gather(sending, return_exceptions=True)
    return ws


def _milliseconds(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        raise ValueError("lag must be a number")
    return value


def create_app(remote, auth, hostname=None, speaker=None):
    name = (hostname or socket.gethostname()).lower()
    app = web.Application(middlewares=[check_source], client_max_size=16 * 1024)
    app[REMOTE] = remote
    app[AUTH] = auth
    app[SPEAKER] = speaker
    app[HOSTNAMES] = frozenset({"localhost", name, f"{name.split('.')[0]}.local"})
    app.on_response_prepare.append(add_headers)
    app.router.add_get("/", index)
    app.router.add_get("/asset/{name}", asset)
    app.router.add_post("/api/pair", pair)
    app.router.add_get("/ws", websocket)
    app.router.add_get("/audio", audio)
    app.router.add_static("/static", WEB)

    async def watch_lock(_app):
        task = asyncio.create_task(remote.guard.run())
        yield
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    app.cleanup_ctx.append(watch_lock)

    if speaker is not None:
        async def own_speaker(_app):
            await speaker.clean_up()  # after a crash the sound may still point at the phone
            yield
            await speaker.close()

        app.cleanup_ctx.append(own_speaker)
    return app
