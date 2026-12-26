"""Restrict a privately launched Ollama to this machine."""

import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

ADDRESS = ("127.0.0.1", 11435)


def executable():
    path = shutil.which("ollama")
    if not path and os.name == "nt":
        candidate = (
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe"
        )
        if candidate.is_file():
            path = str(candidate)
    return path


def env():
    return dict(
        os.environ,
        OLLAMA_HOST="127.0.0.1:11435",
        OLLAMA_NO_CLOUD="1",
        OLLAMA_NUM_PARALLEL="1",
        OLLAMA_MAX_LOADED_MODELS="1",
        OLLAMA_DEBUG="0",
        OLLAMA_KEEP_ALIVE="90s",
    )


def start_ollama():
    binary = executable()
    if not binary:
        return None
    with socket.socket() as test:
        test.settimeout(0.3)
        if test.connect_ex(ADDRESS) == 0:
            return None
    process = subprocess.Popen(
        [binary, "serve"],
        creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0),
        env=env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(60):
        if process.poll() is not None:
            return None
        try:
            with socket.create_connection(ADDRESS, timeout=0.25):
                return process
        except OSError:
            time.sleep(0.15)
    stop_ollama(process)
    return None


def stop_ollama(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
