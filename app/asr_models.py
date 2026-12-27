"""Pinned INT8 speech model files. Downloads run only on explicit request."""

import hashlib
import shutil
import tempfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1] / "models"
PACKS = {
    "stream": (
        "alphacep/vosk-model-streaming-ru",
        "83bbf6f40059480e96251be8aed3d32bc7c80c33",
        {
            "am-onnx/decoder.int8.onnx": (
                1326290,
                "367dec4e6173c40ffc1da4abe72eeedfc5136777778ed3b9dba6e87c9e0ac821",
            ),
            "am-onnx/encoder.int8.onnx": (
                70102144,
                "8716a1b02ac380b517a581ffb5730d3abfd28c1afd499f4f92b42eec4521c0ca",
            ),
            "am-onnx/joiner.int8.onnx": (
                259417,
                "9a1a86d1a42509e6d0cefe68318b30e6c4851aa197ef6e371494600c912e86b2",
            ),
            "lang/tokens.txt": (
                6388,
                "93bbbc0bae6b78c0bbb743d4aa9fded3bb5ff3aac5f0200e3a769a5a05e0fdf6",
            ),
        },
    ),
    "qwen": (
        "csukuangfj2/sherpa-onnx-qwen3-asr-0.6B-int8-2026-03-25",
        "68818b2313fe77bd06f6a7c5068ff3ef59d02b8a",
        {
            "conv_frontend.onnx": (
                44148281,
                "d22dc4423e0940e49884e903d2ea2f7e5567c14fc1aed97e4e26d6b8f208ef9e",
            ),
            "decoder.int8.onnx": (
                755914231,
                "4f6885be5959ae26af3089d38ee7972c5fafbeeb1cf8d5e76eab6d8b61ca5771",
            ),
            "encoder.int8.onnx": (
                182491662,
                "60748d3e6744a57c9c91e1b17424a6c2990567e8adceb0783940c03ed98fa9d9",
            ),
            "tokenizer/merges.txt": (
                1671853,
                "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5",
            ),
            "tokenizer/tokenizer_config.json": (
                12487,
                "4942d005604266809309cabc9f4e9cb89ce855d59b14681fdc0e1cc62ea26c4c",
            ),
            "tokenizer/vocab.json": (
                2776833,
                "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910",
            ),
        },
    ),
}


def folder(name):
    return ROOT / PACKS[name][0].split("/")[-1]


def installed(name):
    base = folder(name)
    try:
        return all(
            (base / rel).is_file() and (base / rel).stat().st_size == size
            for rel, (size, _) in PACKS[name][2].items()
        )
    except OSError:
        return False


async def download(name):
    needed = ["stream", "qwen"] if name == "qwen" else ["stream"]
    missing = [key for key in needed if not installed(key)]
    total = sum(size for key in missing for size, _ in PACKS[key][2].values())
    received, last = 0, -1
    try:
        ROOT.mkdir(parents=True, exist_ok=True)
        if any(folder(key).exists() for key in missing):
            yield b"exists\n"
            return
        if shutil.disk_usage(ROOT).free < total + 32 * 1024**2:
            yield b"space\n"
            return
        async with httpx.AsyncClient(follow_redirects=True, timeout=100) as client:
            for key in missing:
                repo, revision, files = PACKS[key]
                with tempfile.TemporaryDirectory(dir=ROOT, prefix="install-") as work:
                    target = Path(work) / "model"
                    for rel, (size, expected) in files.items():
                        path = target / rel
                        path.parent.mkdir(parents=True, exist_ok=True)
                        digest = hashlib.sha256()
                        count = 0
                        url = f"https://huggingface.co/{repo}/resolve/{revision}/{rel}"
                        async with client.stream("GET", url) as response:
                            response.raise_for_status()
                            with path.open("xb") as out:
                                async for data in response.aiter_bytes(
                                    chunk_size=262144
                                ):
                                    count += len(data)
                                    if count > size:
                                        raise ValueError("size")
                                    out.write(data)
                                    digest.update(data)
                                    received += len(data)
                                    percent = received * 100 // total
                                    if percent != last:
                                        last = percent
                                        yield f"{percent}\n".encode()
                        if count != size or digest.hexdigest() != expected:
                            yield b"invalid\n"
                            return
                    target.rename(folder(key))
        yield b"done\n"
    except (httpx.HTTPError, OSError, ValueError):
        yield b"error\n"
