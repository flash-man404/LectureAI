"""Install only the optional large Russian recognizer, outside of the audio path."""

import asyncio
import hashlib
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

import httpx
from .speech import LARGE_MODEL

# Published size and integrity checksum in https://alphacephei.com/vosk/models/model-list.json.
URL = "https://alphacephei.com/vosk/models/vosk-model-ru-0.42.zip"
SIZE = 1937602113
CHECKSUM = "ae356c0fc8879deed1982d879f40880a"
MAX_UNPACKED = 5 * 1024**3


def files(archive, root):
    total = 0
    for member in archive.infolist():
        parts = PurePosixPath(member.filename).parts
        if (
            not parts
            or parts[0] != LARGE_MODEL.name
            or ".." in parts
            or "\\" in member.filename
            or ":" in member.filename
            or stat.S_ISLNK(member.external_attr >> 16)
        ):
            raise ValueError("unexpected path")
        if member.is_dir():
            continue
        total += member.file_size
        if total > MAX_UNPACKED:
            raise ValueError("unexpected size")
        yield member, root.joinpath(*parts)


async def download():
    if LARGE_MODEL.exists():
        yield b"exists\n"
        return
    base = LARGE_MODEL.parent
    if shutil.disk_usage(base).free < MAX_UNPACKED + SIZE:
        yield b"space\n"
        return
    try:
        with tempfile.TemporaryDirectory(dir=base, prefix="vosk-install-") as work:
            root = Path(work)
            temp = root / "model.zip"
            digest = hashlib.md5(usedforsecurity=False)
            received = 0
            async with httpx.AsyncClient(trust_env=False, timeout=90) as client:
                async with client.stream("GET", URL) as r:
                    r.raise_for_status()
                    with temp.open("xb") as out:
                        percent = -1
                        async for part in r.aiter_bytes(chunk_size=262144):
                            received += len(part)
                            if received > SIZE:
                                raise ValueError("size")
                            out.write(part)
                            digest.update(part)
                            progress = received * 100 // SIZE
                            if progress != percent:
                                percent = progress
                                yield f"{progress}\n".encode()
            if received != SIZE or digest.hexdigest() != CHECKSUM:
                raise ValueError("checksum")
            yield b"unpack\n"
            with zipfile.ZipFile(temp) as archive:
                for member, target in files(archive, root):
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(member) as f, target.open("xb") as out:
                        while data := f.read(262144):
                            out.write(data)
                            await asyncio.sleep(0.001)
            new = root / LARGE_MODEL.name
            if not all(
                (new / f).is_file()
                for f in ("am/final.mdl", "conf/model.conf", "conf/mfcc.conf")
            ):
                raise ValueError("model")
            new.rename(LARGE_MODEL)
        yield b"done\n"
    except (
        httpx.HTTPError,
        OSError,
        zipfile.BadZipFile,
        ValueError,
        RuntimeError,
        EOFError,
    ):
        yield b"error\n"
