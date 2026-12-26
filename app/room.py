"""One optional, read-only viewer on a private interface. No controller routes on the LAN."""

import asyncio
import contextlib
import ipaddress
import secrets
import socket
import time
from pathlib import Path

import uvicorn
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import FileResponse, Response

router = APIRouter(prefix="/api/room")
STATIC = Path(__file__).parent / "static"
NETWORKS = tuple(
    map(ipaddress.ip_network, ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"])
)
PORT = 8766
TTL = 20
active = None
guard = asyncio.Lock()


def interfaces():
    # Windows mobile hotspot adapters may not be registered under the hostname.
    try:
        import psutil

        return {
            entry.address: name
            for name, entries in psutil.net_if_addrs().items()
            for entry in entries
            if entry.family == socket.AF_INET
            and any(ipaddress.ip_address(entry.address) in n for n in NETWORKS)
        }
    except (ImportError, OSError, RuntimeError, NotImplementedError):
        return {}


def addresses():
    names = interfaces()
    if names:
        return sorted(names)
    try:
        hosts = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        return sorted(
            {
                h[4][0]
                for h in hosts
                if any(ipaddress.ip_address(h[4][0]) in n for n in NETWORKS)
            }
        )
    except OSError:
        return []


class ViewerServer(uvicorn.Server):
    # The main Uvicorn keeps ownership of SIGINT.
    def capture_signals(self):
        return contextlib.nullcontext()


class Room:
    def __init__(self, address):
        self.address = address
        self.host = f"{address}:{PORT}"
        self.owner = secrets.token_urlsafe(24)
        self.revision = 0
        self.chunk = b""
        self.last = time.monotonic()
        self.changed = asyncio.Event()
        self.closed = False
        self.task = None
        self.timer = None
        self.viewer = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        self.viewer.middleware("http")(self.lan)
        self.viewer.get("/frame")(self.frame)
        self.viewer.get("/{file:path}")(self.asset)

    async def lan(self, request: Request, call_next):
        if (
            self.closed
            or request.method != "GET"
            or request.headers.get("host") != self.host
            or request.headers.get("origin", "http://" + self.host)
            != "http://" + self.host
        ):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Permissions-Policy": "microphone=(), camera=(), geolocation=()",
                "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'none'",
            }
        )
        return response

    async def asset(self, file: str):
        manifest = {
            "": "reader.html",
            "reader.js": "reader.js",
            "reader.css": "reader.css",
            "vendor/nacl.js": "vendor/nacl.js",
            "mark.svg": "mark.svg",
        }
        if file not in manifest:
            return Response(status_code=404)
        return FileResponse(STATIC / manifest[file])

    async def frame(self, v: int = -1):
        if v == self.revision:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.changed.wait(), 6)
        if self.closed:
            return Response(status_code=410)
        if not self.chunk or v == self.revision:
            return Response(status_code=204)
        return Response(
            self.chunk,
            media_type="application/octet-stream",
            headers={"X-Revision": str(self.revision)},
        )

    def publish(self, data):
        self.last = time.monotonic()
        if data:
            self.chunk = data
            self.revision += 1
            self.changed.set()
            self.changed = asyncio.Event()

    async def start(self):
        listener = socket.socket()
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((self.address, PORT))
            listener.listen(80)
            config = uvicorn.Config(
                self.viewer,
                access_log=False,
                log_level="critical",
                proxy_headers=False,
                lifespan="off",
                limit_concurrency=100,
                timeout_graceful_shutdown=1,
                timeout_keep_alive=3,
                ws="none",
            )
            self.server = ViewerServer(config)
            self.task = asyncio.create_task(self.server.serve(sockets=[listener]))
            for _ in range(100):
                await asyncio.sleep(0.01)
                if self.server.started:
                    self.timer = asyncio.create_task(self.watch())
                    return
            raise OSError("timeout")
        except BaseException:
            listener.close()
            if self.task:
                self.task.cancel()
            raise

    async def watch(self):
        while not self.closed:
            await asyncio.sleep(2)
            if time.monotonic() - self.last > TTL:
                await shutdown_room(self)
                return

    async def close(self):
        self.closed = True
        self.chunk = b""
        self.changed.set()
        if self.timer and self.timer != asyncio.current_task():
            self.timer.cancel()
        if self.task:
            self.server.should_exit = True
            await asyncio.gather(self.task, return_exceptions=True)


async def shutdown_room(expected=None):
    global active
    async with guard:
        if active and (expected is None or expected is active):
            old, active = active, None
            await old.close()


@router.get("/interfaces")
async def list_interfaces():
    return {"addresses": addresses(), "names": interfaces()}


@router.post("/open")
async def open_room(address: str):
    global active
    if address not in addresses():
        return Response(status_code=400)
    async with guard:
        if active:
            return Response(status_code=409)
        room = Room(address)
        try:
            await room.start()
        except OSError:
            return Response(status_code=503)
        active = room
        return {"url": f"http://{room.host}/", "owner": room.owner}


def owner(request, room):
    return room is not None and secrets.compare_digest(
        room.owner.encode(), request.headers.get("x-owner", "").encode()
    )


@router.post("/send")
async def send(request: Request):
    room = active
    if not owner(request, room):
        return Response(status_code=403)
    data = bytearray()
    async for part in request.stream():
        if len(data) + len(part) > 32768:
            return Response(status_code=413)
        data.extend(part)
    if room is not active or (data and len(data) < 40):
        return Response(status_code=400)
    room.publish(bytes(data))
    return Response(status_code=204)


@router.post("/close")
async def close(request: Request):
    room = active
    if not owner(request, room):
        return Response(status_code=403)
    await shutdown_room(room)
    return Response(status_code=204)
