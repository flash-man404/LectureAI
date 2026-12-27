import asyncio
import contextlib
import json
import os
import re
import struct
import sys
import time
from collections import deque
from pathlib import Path

import httpx
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .notes import (
    BASE as OLLAMA_URL,
    MODE,
    MODEL as LLM,
    Batch,
    generate,
    CLOUD,
    MODELS,
)
from . import asr_models
from .refiner import Refiner
from .speech import FRAME, MODEL, LARGE_MODEL
from .room import router as room_routes, shutdown_room

BASE = Path(__file__).resolve().parent
HOST = "127.0.0.1:8765"
ORIGIN = "http://" + HOST


@contextlib.asynccontextmanager
async def lifespan(app):
    yield
    await shutdown_room()


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.include_router(room_routes)
speech_lock = asyncio.Lock()
ai_lock = asyncio.Lock()


@app.middleware("http")
async def local(request: Request, call_next):
    headers = request.headers
    if headers.get("host") != HOST or headers.get("origin", ORIGIN) != ORIGIN:
        return Response(status_code=403)
    if request.method != "GET" and headers.get("origin") != ORIGIN:
        return Response(status_code=403)
    response = await call_next(request)
    response.headers.update(
        {
            "Content-Security-Policy": "default-src 'self'; connect-src 'self' ws://"
            + HOST
            + "; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            "Cache-Control": "no-store",
            "Permissions-Policy": "microphone=(self), camera=(), geolocation=()",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        }
    )
    return response


async def disconnected(request):
    while not await request.is_disconnected():
        await asyncio.sleep(0.2)


@app.post("/api/notes")
async def notes(request: Request):
    if ai_lock.locked():
        return JSONResponse({}, status_code=429)
    if request.headers.get("content-type") != "application/json":
        return JSONResponse({}, status_code=415)
    try:
        data = bytearray()
        async for part in request.stream():
            if len(data) + len(part) > 32768:
                return JSONResponse({}, status_code=413)
            data.extend(part)
        batch = Batch.model_validate_json(data)
    except ValueError:
        return JSONResponse({}, status_code=400)
    if ai_lock.locked():
        return JSONResponse({}, status_code=429)
    async with ai_lock:
        key = None
        if batch.model == CLOUD:
            key = request.headers.get("x-lecture-key", "")
            if request.headers.get(
                "x-online-consent"
            ) != "text-only" or not re.fullmatch(r"[a-zA-Z0-9_.-]{16,512}", key):
                return JSONResponse({}, status_code=403)
        task = asyncio.create_task(generate(batch, key=key))
        gone = asyncio.create_task(disconnected(request))
        try:
            await asyncio.wait({task, gone}, return_when=asyncio.FIRST_COMPLETED)
            if gone.done():
                return Response(status_code=499)
            result = task.result()
            return {"sid": batch.sid, "last": batch.phrases[-1].id, "summary": result}
        except (TimeoutError, httpx.TimeoutException):
            return JSONResponse({}, status_code=504)
        except httpx.HTTPStatusError as err:
            return JSONResponse(
                {},
                status_code=401
                if batch.model == CLOUD and err.response.status_code in (401, 403)
                else 503,
            )
        except httpx.HTTPError:
            return JSONResponse({}, status_code=503)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError):
            return JSONResponse({}, status_code=502)
        finally:
            task.cancel()
            gone.cancel()
            await asyncio.gather(task, gone, return_exceptions=True)


@app.post("/api/warm")
async def warm(request: Request):
    # No prompt or transcript. Load when speech begins, without blocking Vosk.
    target = request.query_params.get("model", LLM)
    if target not in MODELS:
        return Response(status_code=400)
    if MODE != "managed" or ai_lock.locked():
        return Response(status_code=204)
    async with ai_lock, httpx.AsyncClient(trust_env=False, timeout=45) as client:
        load = asyncio.create_task(
            client.post(
                OLLAMA_URL + "/api/generate",
                json={
                    "model": target,
                    "keep_alive": "90s",
                    "stream": False,
                    "options": {"num_ctx": 3072, "num_thread": 1},
                },
            )
        )
        gone = asyncio.create_task(disconnected(request))
        try:
            await asyncio.wait(
                {load, gone}, timeout=45, return_when=asyncio.FIRST_COMPLETED
            )
            if gone.done():
                return Response(status_code=499)
            if load.done() and load.result().is_success:
                return Response(status_code=204)
        except httpx.HTTPError:
            pass
        finally:
            load.cancel()
            gone.cancel()
            await asyncio.gather(load, gone, return_exceptions=True)
    return Response(status_code=503)


@app.post("/api/release")
async def release(model: str = LLM):
    target = model
    if target not in MODELS:
        return Response(status_code=400)
    # The packaged launcher owns a dedicated instance. Never unload a shared one.
    if MODE == "managed":
        try:
            async with asyncio.timeout(4), ai_lock:
                async with httpx.AsyncClient(trust_env=False, timeout=3) as client:
                    await client.post(
                        OLLAMA_URL + "/api/generate",
                        json={"model": target, "keep_alive": 0},
                    )
        except (httpx.HTTPError, TimeoutError):
            pass
    return Response(status_code=204)


@app.get("/api/status")
async def status():
    return {
        "version": "1.2.0",
        "speech": (MODEL / "am/final.mdl").is_file(),
        "stream": asr_models.installed("stream"),
        "qwen": asr_models.installed("qwen"),
        "large": (LARGE_MODEL / "am/final.mdl").is_file(),
    }


@app.get("/api/models")
async def models():
    found = []
    if MODE != "disabled":
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=3) as client:
                data = (await client.get(OLLAMA_URL + "/api/tags")).json()
                found = [m["name"] for m in data["models"] if m.get("name") in MODELS]
        except (httpx.HTTPError, ValueError, KeyError, AttributeError, TypeError):
            return {"installed": [], "install": False}
    return {"installed": found, "install": MODE == "managed"}


@app.post("/api/install-speech")
async def install_speech(request: Request, model: str = "large"):
    if model not in ("large", "stream", "qwen"):
        return Response(status_code=400)
    if request.headers.get("x-download") != "confirm":
        return Response(status_code=403)
    if ai_lock.locked() or speech_lock.locked():
        return Response(status_code=409)
    from .install_speech import download

    async def stream():
        async with ai_lock:
            steps = download() if model == "large" else asr_models.download(model)
            async for line in steps:
                yield line

    return StreamingResponse(stream(), media_type="text/plain")


@app.post("/api/install")
async def install(request: Request, model: str):
    # Downloads are deliberate actions, only for local, pre-defined models.
    if (
        MODE != "managed"
        or model not in MODELS
        or request.headers.get("x-download") != "confirm"
    ):
        return Response(status_code=403)
    if ai_lock.locked() or speech_lock.locked():
        return Response(status_code=409)

    async def progress():
        async with ai_lock:
            try:
                async with httpx.AsyncClient(trust_env=False, timeout=120) as client:
                    async with client.stream(
                        "POST",
                        OLLAMA_URL + "/api/pull",
                        json={"name": model, "stream": True},
                    ) as stream:
                        stream.raise_for_status()
                        async for line in stream.aiter_lines():
                            info = json.loads(line)
                            if info.get("error"):
                                break
                            if info.get("status") == "success":
                                yield b"done\n"
                                return
                            if info.get("total", 0) > 1000000:
                                yield (
                                    "%d\n"
                                    % (info.get("completed", 0) * 100 // info["total"])
                                ).encode()
            except (httpx.HTTPError, ValueError, TypeError, AttributeError):
                pass
            yield b"error\n"

    return StreamingResponse(progress(), media_type="text/plain")


class Fault(Exception):
    pass


class AudioPipe:
    """The socket reader never waits for a Vosk result. Bound both pipe directions."""

    def __init__(self, socket, sid, number):
        self.socket, self.sid, self.number = socket, sid, number
        self.pending = deque()
        self.process = None
        self.received = 0
        self.reviewer = None

    async def start(self, terms):
        env = dict(
            os.environ,
            OPENBLAS_NUM_THREADS="1",
            OMP_NUM_THREADS="1",
            MKL_NUM_THREADS="1",
        )
        self.process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "app.worker",
            cwd=BASE.parent,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        self.process.stdin.write((json.dumps(terms) + "\n").encode())
        try:
            # The worker uses print(), which writes CRLF on Windows and LF on Linux.
            line = await asyncio.wait_for(
                self.process.stdout.readline(),
                90
                if terms.get("large")
                else 60
                if terms.get("speech") in ("stream", "qwen")
                else 25,
            )
        except TimeoutError:
            raise Fault("startup_timeout")
        status = line.rstrip(b"\r\n")
        if status != b"ready":
            if status in (b"library", b"model_load"):
                raise Fault(status.decode("ascii"))
            raise Fault("startup")
        if terms.get("speech") == "qwen":
            self.reviewer = Refiner(terms["terms"])
            if asr_models.installed("qwen"):
                await self.reviewer.start(env)
        await self.socket.send_json({"type": "ready", "sid": self.sid})
        self.last_frame = time.monotonic()

    async def receive(self):
        while True:
            msg = await self.socket.receive()
            if msg["type"] == "websocket.disconnect":
                return
            raw = msg.get("bytes")
            if not raw or len(raw) != FRAME + 8:
                raise Fault("protocol")
            seq, ms = struct.unpack_from(">II", raw)
            if seq <= self.received:
                continue
            if seq != self.received + 1:
                raise Fault("missing")
            if len(self.pending) >= 24:
                raise Fault("overload")
            self.received, self.last_frame = seq, time.monotonic()
            self.pending.append(
                (seq, ms, self.last_frame, raw[8:] if self.reviewer else None)
            )
            self.process.stdin.write(raw[8:])
            await self.process.stdin.drain()

    async def results(self):
        while True:
            line = await self.process.stdout.readline()
            if not line:
                raise Fault("worker")
            seq, ms, _, pcm = self.pending.popleft()
            fragments = []
            review = self.reviewer
            if review:
                review.frames.append(pcm)
                fragments.extend(review.poll())
            for value, final, uncertain, *extra in json.loads(line):
                item = dict(
                    id=self.number,
                    ms=ms,
                    text=value,
                    final=final,
                    sid=self.sid,
                    uncertain=uncertain,
                )
                if final:
                    self.number += 1
                    if review:
                        fragments.extend(review.poll(force=True))
                        # Avoid scheduling two expensive passes on the same CPU.
                        if extra and len(self.pending) < 4 and not ai_lock.locked():
                            item = review.submit(item, extra[0])
                fragments.append(item)
            await self.socket.send_json(
                dict(
                    type="ack",
                    sid=self.sid,
                    seq=seq,
                    queue=len(self.pending),
                    fragments=fragments,
                    refiner=review.state() if review else None,
                )
            )

    async def watchdog(self):
        while True:
            await asyncio.sleep(0.2)
            now = time.monotonic()
            if now - self.last_frame > 4:
                raise Fault("input")
            if self.pending and now - self.pending[0][2] > 2:
                raise Fault("stalled")

    async def run(self):
        tasks = [
            asyncio.create_task(f())
            for f in (self.receive, self.results, self.watchdog)
        ]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def close(self):
        if self.process:
            if self.process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    self.process.kill()
            await self.process.wait()
        if self.reviewer:
            await self.reviewer.close()
        self.pending.clear()


@app.websocket("/audio")
async def audio(socket: WebSocket):
    if socket.headers.get("host") != HOST or socket.headers.get("origin") != ORIGIN:
        await socket.close(code=1008)
        return
    await socket.accept()
    pipe = None
    try:
        try:
            msg = await asyncio.wait_for(socket.receive_json(), 5)
            if (
                not isinstance(msg, dict)
                or not isinstance(msg.get("sid"), str)
                or not re.fullmatch(r"[a-z0-9-]{1,64}", msg["sid"])
            ):
                raise Fault("protocol")
            terms, number = msg.get("terms", ""), msg.get("next", 1)
            if (
                not isinstance(terms, str)
                or len(terms) > 3000
                or type(number) is not int
                or number < 1
            ):
                raise Fault("protocol")
            speech = msg.get("speech", "small")
            if speech not in ("small", "large", "stream", "qwen"):
                raise Fault("protocol")
            large = speech == "large"
            if speech in ("stream", "qwen"):
                if not asr_models.installed("stream"):
                    raise Fault("stream_model")
            elif not ((LARGE_MODEL if large else MODEL) / "am/final.mdl").is_file():
                raise Fault("model")
            if speech_lock.locked():
                raise Fault("busy")
            async with speech_lock:
                pipe = AudioPipe(socket, msg["sid"], number)
                try:
                    await pipe.start({"terms": terms, "large": large, "speech": speech})
                    await pipe.run()
                finally:
                    await pipe.close()
        except Fault as error:
            await socket.send_json({"type": "fault", "reason": str(error)})
        except (ValueError, KeyError, TimeoutError, OSError):
            await socket.send_json({"type": "fault", "reason": "worker"})
    except (WebSocketDisconnect, RuntimeError, OSError):
        pass
    finally:
        with contextlib.suppress(RuntimeError, OSError, WebSocketDisconnect):
            await socket.close()


app.mount("/", StaticFiles(directory=BASE / "static", html=True))
