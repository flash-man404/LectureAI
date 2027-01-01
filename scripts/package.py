"""Build source and optional Windows bundle from a prepared model ZIP and wheelhouse."""

import argparse
import hashlib
from pathlib import Path
import zipfile

from scripts.setup_models import SHA

ROOT = Path(__file__).resolve().parents[1]


def build(win=None, archive=None):
    target = ROOT / (
        "LectureAI-1.2.0-Windows-dev.zip" if win else "LectureAI-1.2.0-source.zip"
    )
    dirs = ["app", "scripts", "tests"]
    sources = [
        "run.py",
        ".gitignore",
        "README.md",
        "README.en.md",
        "LICENSE",
        "PROTOCOL.md",
        ".gitattributes",
        "LectureAI-1.1-Demo.html",
        "LectureAI-1.1.png",
        "start.cmd",
        "install.cmd",
        "requirements.in",
        "requirements.txt",
        "requirements-test.txt",
        "requirements-fixture.txt",
        "models/Apache-2.0.txt",
    ]
    for name in (
        "LectureAI/START.cmd",
        "LectureAI/КАК ЗАПУСТИТЬ.txt",
        "LectureAI/system/COMPONENTS.txt",
        "LectureAI/system/portable.py",
    ):
        if (ROOT / name).is_file():
            sources.append(name)
    for folder in dirs:
        sources.extend(
            str(p.relative_to(ROOT))
            for p in (ROOT / folder).rglob("*")
            if p.is_file()
            and "__pycache__" not in p.parts
            and p.name not in {"build_update.py", "update_windows.py"}
        )
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as out:
        for name in sorted(sources):
            out.write(ROOT / name, "LectureAI/" + name)
        if win:
            if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA:
                raise ValueError("Vosk ZIP")
            out.write(
                archive,
                "LectureAI/models/vosk-model-small-ru-0.22.zip",
                zipfile.ZIP_STORED,
            )
            for path in sorted(win.glob("*.whl")):
                out.write(path, "LectureAI/wheels/" + path.name, zipfile.ZIP_STORED)
    with zipfile.ZipFile(target) as src:
        assert src.testzip() is None
        print(target.name, len(src.namelist()), target.stat().st_size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheels", type=Path)
    parser.add_argument("--vosk", type=Path)
    opts = parser.parse_args()
    build()
    if opts.wheels and opts.vosk:
        build(opts.wheels, opts.vosk)
