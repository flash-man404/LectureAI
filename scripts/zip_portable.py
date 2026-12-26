"""Pack only the portable runtime, excluding caches and machine-specific state."""

from pathlib import Path
import hashlib
import json
import zipfile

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


def build():
    common = [
        p
        for p in PACKAGE.rglob("*")
        if p.is_file()
        and not p.is_relative_to(QWEN)
        and "__pycache__" not in p.parts
        and p.suffix not in (".log", ".pyc")
    ]
    for kind in ("Compact", "Offline"):
        archive = ROOT / f"LectureAI-1.1.0-{kind}.zip"
        with zipfile.ZipFile(
            archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5
        ) as z:
            for path in sorted(common):
                z.write(path, path.relative_to(ROOT))
            if kind == "Offline":
                for path in model_files():
                    z.write(
                        path, path.relative_to(ROOT), compress_type=zipfile.ZIP_STORED
                    )
        with zipfile.ZipFile(archive) as check:
            assert check.testzip() is None
            assert "LectureAI/START.cmd" in check.namelist()
            assert "LectureAI/system/python/python.exe" in check.namelist()
            assert "LectureAI/system/ollama/ollama.exe" in check.namelist()
            print(
                archive.name, archive.stat().st_size, len(check.namelist()), flush=True
            )


if __name__ == "__main__":
    build()
