"""Pack only the portable runtime, excluding caches and machine-specific state."""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

from app.asr_models import PACKS

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "LectureAI"
QWEN = PACKAGE / "system/models/qwen"
MANIFEST = QWEN / "manifests/registry.ollama.ai/library/qwen2.5/1.5b"


def model_files():
    raw = MANIFEST.read_bytes()
    assert hashlib.sha256(raw).hexdigest().startswith("65ec06548149")
    data = json.loads(raw)
    yield MANIFEST
    for part in [data["config"], *data["layers"]]:
        path = QWEN / "blobs" / part["digest"].replace(":", "-")
        assert path.stat().st_size == part["size"]
        with path.open("rb") as f:
            assert (
                hashlib.file_digest(f, "sha256").hexdigest()
                == part["digest"].split(":")[1]
            )
        yield path


ASR = PACKS["qwen"][0].split("/")[-1]
STREAM = PACKS["stream"][0].split("/")[-1]


def verify_asr(root, key):
    for rel, (size, expected) in PACKS[key][2].items():
        path = root / rel
        with path.open("rb") as f:
            if (
                path.stat().st_size != size
                or hashlib.file_digest(f, "sha256").hexdigest() != expected
            ):
                raise ValueError(f"Файл повреждён {rel}")


def build(kinds, asr):
    models = PACKAGE / "system/models"
    verify_asr(models / STREAM, "stream")
    if "Offline" in kinds:
        verify_asr(asr, "qwen")

    common = [
        p
        for p in PACKAGE.rglob("*")
        if p.is_file()
        and (
            not p.is_relative_to(models)
            or p.relative_to(models).parts[0]
            in ("Apache-2.0.txt", STREAM, "vosk-model-small-ru-0.22")
        )
        and "__pycache__" not in p.parts
        and p.suffix not in (".log", ".pyc")
    ]
    for kind in kinds:
        archive = ROOT / f"LectureAI-1.2.0-{kind}.zip"
        with zipfile.ZipFile(
            archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5
        ) as z:
            for path in sorted(common):
                z.write(path, path.relative_to(ROOT))
            if kind == "Offline":
                for rel in PACKS["qwen"][2]:
                    z.write(
                        asr / rel,
                        "LectureAI/system/models/" + ASR + "/" + rel,
                        compress_type=zipfile.ZIP_DEFLATED,
                        compresslevel=2,
                    )
                for path in model_files():
                    z.write(
                        path, path.relative_to(ROOT), compress_type=zipfile.ZIP_STORED
                    )
        with zipfile.ZipFile(archive) as check:
            assert check.testzip() is None
            assert "LectureAI/START.cmd" in check.namelist()
            assert (
                "LectureAI/system/models/" + ASR + "/conv_frontend.onnx"
                in check.namelist()
            ) == (kind == "Offline")
            assert (
                "LectureAI/system/python/packages/sherpa_onnx/lib/onnxruntime.dll"
                in check.namelist()
            )
            assert "LectureAI/system/python/python.exe" in check.namelist()
            assert "LectureAI/system/ollama/ollama.exe" in check.namelist()
            print(
                archive.name, archive.stat().st_size, len(check.namelist()), flush=True
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kind", choices=["Compact", "Offline"])
    parser.add_argument("--asr", type=Path, default=PACKAGE / "system/models" / ASR)
    args = parser.parse_args()
    build([args.kind] if args.kind else ["Compact", "Offline"], args.asr)
