"""Portable Windows launch with a loopback control surface. No installation or registry changes."""

import os
from pathlib import Path
import runpy
import socket
import subprocess
import sys

from app.runtime import env, start_ollama, stop_ollama

HERE = Path(__file__).resolve().parent
ENGINE = HERE / "ollama" / "ollama.exe"
MODELS = HERE / "models" / "qwen"
MODEL = "qwen2.5:1.5b"


def ensure_summary():
    manifest = MODELS / "manifests/registry.ollama.ai/library/qwen2.5/1.5b"
    if not manifest.is_file():
        # The optional download is started explicitly in the UI.
        return False
    return (
        subprocess.run(
            [ENGINE, "show", MODEL], env=env(), capture_output=True, timeout=20
        ).returncode
        == 0
    )


def main():
    os.chdir(HERE)
    os.environ["PATH"] = str(ENGINE.parent) + os.pathsep + os.environ.get("PATH", "")
    os.environ["OLLAMA_MODELS"] = str(MODELS)
    with socket.socket() as test:
        test.settimeout(0.35)
        if test.connect_ex(("127.0.0.1", 8765)) == 0:
            print(
                "Порт 8765 занят. Если программа уже работает, откройте http://127.0.0.1:8765/"
            )
            return 1
    print("Лекция ИИ 1.2.0   •   Запуск на этом компьютере")
    MODELS.mkdir(parents=True, exist_ok=True)
    process = None
    try:
        try:
            if ENGINE.is_file():
                process = start_ollama()
            ready = bool(process) and ensure_summary()
        except (OSError, EOFError, subprocess.TimeoutExpired):
            ready = False
        os.environ["LECTURE_OLLAMA"] = "managed" if process else "disabled"
        if ready:
            print("Модель Qwen2.5 доступна.")
        else:
            print(
                "Доступен конспект по ключевым фразам. Модель можно выбрать в настройках."
            )
        print("Оставьте это окно открытым на время занятия.")
        sys.argv = ["run.py", "--check-voice"]
        runpy.run_module("run", run_name="__main__")
    finally:
        stop_ollama(process)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
